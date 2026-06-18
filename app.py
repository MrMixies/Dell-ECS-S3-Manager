import customtkinter as ctk
from tkinter import messagebox, filedialog
import boto3
import botocore
from botocore.config import Config
from botocore.exceptions import ClientError
import threading
import urllib3
import os
import time
import sys
from datetime import datetime

# Désactivation des alertes SSL pour les certificats auto-signés
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Configuration générale de CustomTkinter
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ----------------- UTILS -----------------
def format_size(bytes_size):
    """Formate une taille en octets de manière lisible."""
    if bytes_size is None or bytes_size == "-":
        return "-"
    try:
        bytes_size = float(bytes_size)
    except ValueError:
        return "-"
    for unit in ['Octets', 'Ko', 'Mo', 'Go', 'To', 'Po']:
        if bytes_size < 1024.0:
            return f"{bytes_size:.2f} {unit}"
        bytes_size /= 1024.0
    return f"{bytes_size:.2f} Eoctets"

def get_aws_profiles():
    """Récupère les profils AWS locaux disponibles."""
    try:
        session = botocore.session.Session()
        return session.available_profiles
    except Exception:
        return []

# ----------------- CLASSE PRINCIPALE IHM -----------------
class DellECSManagerApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        
        # Configuration de la fenêtre
        self.title("Dell ECS S3 Manager")
        self.geometry("1300x800")
        self.minsize(1100, 700)
        
        # Variables de session
        self.s3_client = None
        self.active_bucket = None
        self.current_prefix = ""
        self.continuation_tokens = [""]
        self.current_page = 0
        self.selected_file_key = None
        self.verify_ssl = False
        
        # État de l'audit
        self.audit_status = "idle"  # idle, running, completed
        self.audit_progress = {"objects": 0, "size": 0, "current_key": ""}
        self.audit_result = None
        
        # Configuration de la grille principale
        self.grid_columnconfigure(0, weight=1) # Sidebar (connexion)
        self.grid_columnconfigure(1, weight=4) # Contenu principal
        self.grid_rowconfigure(0, weight=1)
        
        # 1. Sidebar de connexion
        self.init_sidebar()
        
        # 2. Zone de contenu principal (vide au début)
        self.main_container = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        self.main_container.grid(row=0, column=1, sticky="nsew", padx=15, pady=15)
        
        self.show_welcome_screen()

    # ----------------- SIDEBAR DE CONNEXION -----------------
    def init_sidebar(self):
        sidebar = ctk.CTkFrame(self, width=280, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew", padx=0, pady=0)
        sidebar.grid_rowconfigure(18, weight=1) # Pousse le bas
        
        # Titre sidebar
        title_label = ctk.CTkLabel(sidebar, text="🔌 CONNEXION", font=ctk.CTkFont(family="Outfit", size=18, weight="bold"))
        title_label.grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")
        
        # Sélecteur de méthode d'authentification
        self.auth_mode_var = ctk.StringVar(value="Dynamique")
        auth_mode_menu = ctk.CTkOptionMenu(
            sidebar, values=["Saisie dynamique", "Profil AWS local"],
            variable=self.auth_mode_var, command=self.toggle_auth_mode
        )
        auth_mode_menu.grid(row=1, column=0, padx=20, pady=10, sticky="ew")
        
        # Endpoint URL
        lbl_endpoint = ctk.CTkLabel(sidebar, text="Endpoint URL :", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_endpoint.grid(row=2, column=0, padx=20, pady=(10, 2), sticky="w")
        self.endpoint_entry = ctk.CTkEntry(sidebar, placeholder_text="https://ecs.corp.local:9021")
        self.endpoint_entry.insert(0, os.environ.get("S3_ENDPOINT", "https://ecs.mycorp.local:9021"))
        self.endpoint_entry.grid(row=3, column=0, padx=20, pady=5, sticky="ew")
        
        # SSL Verify
        self.ssl_verify_var = ctk.BooleanVar(value=False)
        self.ssl_checkbox = ctk.CTkCheckBox(sidebar, text="Vérifier les certificats SSL", variable=self.ssl_verify_var)
        self.ssl_checkbox.grid(row=4, column=0, padx=20, pady=10, sticky="w")
        
        # --- Paramètres de compatibilité S3 ---
        # Version de la signature S3
        lbl_sig = ctk.CTkLabel(sidebar, text="Version de Signature S3 :", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_sig.grid(row=5, column=0, padx=20, pady=(5, 2), sticky="w")
        self.signature_var = ctk.StringVar(value="Signature v4")
        self.signature_menu = ctk.CTkOptionMenu(sidebar, values=["Signature v4", "Signature v2"], variable=self.signature_var)
        self.signature_menu.grid(row=6, column=0, padx=20, pady=5, sticky="ew")
        
        # Région (Optionnelle)
        lbl_region = ctk.CTkLabel(sidebar, text="Région (Optionnel) :", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_region.grid(row=7, column=0, padx=20, pady=(5, 2), sticky="w")
        self.region_entry = ctk.CTkEntry(sidebar, placeholder_text="Ex: us-east-1")
        self.region_entry.grid(row=8, column=0, padx=20, pady=5, sticky="ew")

        # Namespace Dell ECS (Optionnel)
        lbl_namespace = ctk.CTkLabel(sidebar, text="Namespace Dell ECS (Optionnel) :", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_namespace.grid(row=9, column=0, padx=20, pady=(5, 2), sticky="w")
        self.namespace_entry = ctk.CTkEntry(sidebar, placeholder_text="Ex: mon-namespace")
        self.namespace_entry.grid(row=10, column=0, padx=20, pady=5, sticky="ew")
        
        # --- Zone Dynamique ---
        # Access Key
        self.lbl_access = ctk.CTkLabel(sidebar, text="Access Key ID :", font=ctk.CTkFont(size=11, weight="bold"))
        self.lbl_access.grid(row=11, column=0, padx=20, pady=(5, 2), sticky="w")
        self.access_key_entry = ctk.CTkEntry(sidebar, placeholder_text="Votre clé d'accès")
        self.access_key_entry.insert(0, os.environ.get("AWS_ACCESS_KEY_ID", ""))
        self.access_key_entry.grid(row=12, column=0, padx=20, pady=5, sticky="ew")
        
        # Secret Key
        self.lbl_secret = ctk.CTkLabel(sidebar, text="Secret Access Key :", font=ctk.CTkFont(size=11, weight="bold"))
        self.lbl_secret.grid(row=13, column=0, padx=20, pady=(5, 2), sticky="w")
        self.secret_key_entry = ctk.CTkEntry(sidebar, placeholder_text="Clé secrète", show="*")
        self.secret_key_entry.insert(0, os.environ.get("AWS_SECRET_ACCESS_KEY", ""))
        self.secret_key_entry.grid(row=14, column=0, padx=20, pady=5, sticky="ew")
        
        # --- Zone Profil local (Masquée par défaut) ---
        self.lbl_profile = ctk.CTkLabel(sidebar, text="Choisir le Profil AWS :", font=ctk.CTkFont(size=11, weight="bold"))
        self.profiles_list = get_aws_profiles()
        self.profile_select = ctk.CTkOptionMenu(sidebar, values=self.profiles_list if self.profiles_list else ["Aucun profil trouvé"])
        
        # Bouton Connexion
        self.connect_btn = ctk.CTkButton(sidebar, text="Se Connecter", command=self.handle_connection, font=ctk.CTkFont(weight="bold"))
        self.connect_btn.grid(row=15, column=0, padx=20, pady=20, sticky="ew")
        
        # Status Label
        self.conn_status_label = ctk.CTkLabel(sidebar, text="Déconnecté", text_color="#ef4444", font=ctk.CTkFont(size=12, weight="bold"))
        self.conn_status_label.grid(row=16, column=0, padx=20, pady=10, sticky="ew")
        
        # Aide réseau en bas de la sidebar
        help_box = ctk.CTkFrame(sidebar, fg_color="transparent", border_width=1, border_color="#1e293b")
        help_box.grid(row=17, column=0, padx=20, pady=10, sticky="ew")
        lbl_help = ctk.CTkLabel(help_box, text="🌐 Ports Dell ECS\nHTTP : 9020 | HTTPS : 9021\n\n🛡️ verify=False désactive SSL\npour les certificats auto-signés.", 
                                font=ctk.CTkFont(size=10), justify="left")
        lbl_help.pack(padx=10, pady=10)

    def toggle_auth_mode(self, mode):
        """Affiche ou masque les champs en fonction de la méthode d'authentification choisie."""
        if mode == "Saisie dynamique":
            self.lbl_profile.grid_forget()
            self.profile_select.grid_forget()
            
            self.lbl_access.grid(row=11, column=0, padx=20, pady=(5, 2), sticky="w")
            self.access_key_entry.grid(row=12, column=0, padx=20, pady=5, sticky="ew")
            self.lbl_secret.grid(row=13, column=0, padx=20, pady=(5, 2), sticky="w")
            self.secret_key_entry.grid(row=14, column=0, padx=20, pady=5, sticky="ew")
        else:
            self.lbl_access.grid_forget()
            self.access_key_entry.grid_forget()
            self.lbl_secret.grid_forget()
            self.secret_key_entry.grid_forget()
            
            self.lbl_profile.grid(row=11, column=0, padx=20, pady=(5, 2), sticky="w")
            self.profile_select.grid(row=12, column=0, padx=20, pady=5, sticky="ew")

    # ----------------- LOGIQUE DE CONNEXION -----------------
    def handle_connection(self):
        """Gère le clic sur le bouton de connexion S3."""
        endpoint = self.endpoint_entry.get().strip()
        verify_ssl = self.ssl_verify_var.get()
        sig_version = self.signature_var.get()
        region = self.region_entry.get().strip()
        if not region:
            region = None
        namespace = self.namespace_entry.get().strip()
        if not namespace:
            namespace = None
        
        # Si déjà connecté, le bouton sert à se déconnecter
        if self.s3_client is not None:
            self.disconnect_s3()
            return
            
        self.connect_btn.configure(state="disabled", text="Connexion...")
        
        if self.auth_mode_var.get() == "Saisie dynamique":
            access_key = self.access_key_entry.get().strip()
            secret_key = self.secret_key_entry.get().strip()
            
            if not endpoint or not access_key or not secret_key:
                messagebox.showerror("Champs requis", "Veuillez remplir l'ensemble des champs d'authentification.")
                self.connect_btn.configure(state="normal", text="Se Connecter")
                return
                
            # Lancement de la connexion dans un thread pour ne pas geler l'UI
            t = threading.Thread(target=self.thread_connect, args=(endpoint, access_key, secret_key, verify_ssl, sig_version, region, namespace))
            t.start()
        else:
            profile = self.profile_select.get()
            if not profile or profile == "Aucun profil trouvé":
                messagebox.showerror("Profil manquant", "Veuillez configurer ou choisir un profil valide.")
                self.connect_btn.configure(state="normal", text="Se Connecter")
                return
            t = threading.Thread(target=self.thread_connect_profile, args=(profile, endpoint, verify_ssl, sig_version, region, namespace))
            t.start()

    def thread_connect(self, endpoint, access, secret, verify, sig_version, region, namespace):
        try:
            config_params = {'s3': {'addressing_style': 'path'}}
            if sig_version == "Signature v4":
                config_params['signature_version'] = 's3v4'
            else:
                config_params['signature_version'] = 's3' # Signature v2
                
            config = Config(**config_params)
            
            # Formatage de l'access key si un namespace est fourni
            effective_endpoint = endpoint
            effective_access = access
            if namespace:
                from urllib.parse import urlparse
                parsed = urlparse(endpoint)
                hostname = parsed.hostname
                if hostname and not hostname.startswith(f"{namespace}."):
                    if '@' not in access:
                        effective_access = f"{access}@{namespace}"
            
            client_kwargs = {
                'service_name': 's3',
                'endpoint_url': effective_endpoint,
                'aws_access_key_id': effective_access,
                'aws_secret_access_key': secret,
                'verify': verify,
                'config': config
            }
            if region:
                client_kwargs['region_name'] = region
                
            client = boto3.client(**client_kwargs)
            
            if namespace:
                def add_namespace_header(request, **kwargs):
                    request.headers['x-emc-namespace'] = namespace
                client.meta.events.register('before-sign.s3', add_namespace_header)
                
            # Test léger des permissions
            client.list_buckets()
            self.s3_client = client
            self.verify_ssl = verify
            self.after(0, self.connection_success, f"Connecté à {effective_endpoint}")
        except ClientError as e:
            self.after(0, self.connection_failed, f"Erreur API : {e.response['Error']['Message']}")
        except Exception as e:
            self.after(0, self.connection_failed, f"Erreur : {str(e)}")

    def thread_connect_profile(self, profile, endpoint, verify, sig_version, region, namespace):
        try:
            session = boto3.Session(profile_name=profile)
            
            config_params = {'s3': {'addressing_style': 'path'}}
            if sig_version == "Signature v4":
                config_params['signature_version'] = 's3v4'
            else:
                config_params['signature_version'] = 's3'
                
            config = Config(**config_params)
            
            effective_endpoint = endpoint
            
            client_kwargs = {
                'service_name': 's3',
                'endpoint_url': effective_endpoint,
                'verify': verify,
                'config': config
            }
            if region:
                client_kwargs['region_name'] = region
                
            client = session.client(**client_kwargs)
            
            if namespace:
                def add_namespace_header(request, **kwargs):
                    request.headers['x-emc-namespace'] = namespace
                client.meta.events.register('before-sign.s3', add_namespace_header)
                
            client.list_buckets()
            self.s3_client = client
            self.verify_ssl = verify
            self.after(0, self.connection_success, f"Connecté avec le profil {profile}")
        except Exception as e:
            self.after(0, self.connection_failed, f"Erreur : {str(e)}")

    def connection_success(self, msg):
        self.connect_btn.configure(state="normal", text="Se Déconnecter", fg_color="#dc2626", hover_color="#b91c1c")
        self.conn_status_label.configure(text="🟢 Connecté", text_color="#10b981")
        
        # Charger l'application principale
        self.clear_main_container()
        self.init_main_app()

    def connection_failed(self, err_msg):
        self.connect_btn.configure(state="normal", text="Se Connecter")
        self.conn_status_label.configure(text="🔴 Erreur de connexion", text_color="#ef4444")
        messagebox.showerror("Échec de la connexion", err_msg)

    def disconnect_s3(self):
        self.s3_client = None
        self.active_bucket = None
        self.current_prefix = ""
        self.continuation_tokens = [""]
        self.current_page = 0
        self.selected_file_key = None
        self.connect_btn.configure(state="normal", text="Se Connecter", fg_color=("#3b82f6", "#1d4ed8"), hover_color=("#2563eb", "#1e40af"))
        self.conn_status_label.configure(text="Déconnecté", text_color="#ef4444")
        self.clear_main_container()
        self.show_welcome_screen()

    # ----------------- AFFICHAGE CONTENU -----------------
    def clear_main_container(self):
        for widget in self.main_container.winfo_children():
            widget.destroy()

    def show_welcome_screen(self):
        self.clear_main_container()
        
        # Panel central d'accueil
        welcome_frame = ctk.CTkFrame(self.main_container, corner_radius=12, border_width=1, border_color="#1e293b")
        welcome_frame.pack(expand=True, fill="both", padx=40, pady=40)
        
        welcome_title = ctk.CTkLabel(welcome_frame, text="💾 Dell ECS S3 Manager", font=ctk.CTkFont(family="Outfit", size=32, weight="bold"))
        welcome_title.pack(pady=(60, 10))
        
        welcome_sub = ctk.CTkLabel(welcome_frame, text="Outil interne de gestion, d'audit et d'administration de vos buckets.", font=ctk.CTkFont(size=14), text_color="#94a3b8")
        welcome_sub.pack(pady=(0, 40))
        
        # Description
        desc_box = ctk.CTkFrame(welcome_frame, fg_color="transparent")
        desc_box.pack(pady=10)
        
        features = [
            "📂 Explorateur Virtuel avec arborescence et pagination (Lazy loading 1000 objets)",
            "📥 Upload / Download directs avec barres de progression",
            "🔗 Partage sécurisé d'objets via génération d'URLs présignées",
            "⏳ Gestion du Versioning (Visualisation, téléchargement historique et purge définitive)",
            "📊 Audit asynchrone pour calculer le volume de stockage (Go/To) sans blocage d'IHM",
            "⏳ Visualisation et modification des règles de Cycle de vie (Lifecycle Rules)"
        ]
        
        for feat in features:
            f_label = ctk.CTkLabel(desc_box, text=feat, font=ctk.CTkFont(size=13), anchor="w", justify="left")
            f_label.pack(pady=5, fill="x")
            
        hint_label = ctk.CTkLabel(welcome_frame, text="👈 Veuillez saisir vos identifiants dans le volet de gauche pour commencer.", font=ctk.CTkFont(size=12, slant="italic"), text_color="#38bdf8")
        hint_label.pack(pady=(40, 20))

    # ----------------- APPLICATION PRINCIPALE (ONGLETS) -----------------
    def init_main_app(self):
        self.tabview = ctk.CTkTabview(self.main_container, corner_radius=12)
        self.tabview.pack(expand=True, fill="both")
        
        # Ajout des onglets
        self.tab_explorer = self.tabview.add("📂 Explorateur & Fichiers")
        self.tab_audit = self.tabview.add("📊 Audit & Volume")
        self.tab_lifecycle = self.tabview.add("⏳ Cycle de vie")
        
        # Initialiser les composants de chaque onglet
        self.init_explorer_tab()
        self.init_audit_tab()
        self.init_lifecycle_tab()

    # ----------------- ONGLET 1 : EXPLORATEUR -----------------
    def init_explorer_tab(self):
        # Configuration grille de l'onglet Explorateur
        self.tab_explorer.grid_columnconfigure(0, weight=3) # Liste des fichiers
        self.tab_explorer.grid_columnconfigure(1, weight=1) # Volet actions
        self.tab_explorer.grid_rowconfigure(1, weight=1)
        
        # --- COLONNE GAUCHE (Exploration) ---
        left_pane = ctk.CTkFrame(self.tab_explorer, fg_color="transparent")
        left_pane.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, 10), pady=0)
        left_pane.grid_columnconfigure(0, weight=1)
        left_pane.grid_rowconfigure(2, weight=1) # Scroll frame prend tout l'espace
        
        # Top Bar : Choix Bucket
        top_bar = ctk.CTkFrame(left_pane, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        
        ctk.CTkLabel(top_bar, text="Bucket actif :", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=5)
        
        # Lister les buckets
        try:
            buckets_resp = self.s3_client.list_buckets()
            self.buckets_list = [b['Name'] for b in buckets_resp.get('Buckets', [])]
        except Exception:
            self.buckets_list = []
            
        self.bucket_menu = ctk.CTkOptionMenu(top_bar, values=self.buckets_list, command=self.on_bucket_change)
        self.bucket_menu.pack(side="left", padx=10)
        if self.buckets_list:
            self.active_bucket = self.buckets_list[0]
            
        # Fil d'ariane / Chemin courant
        path_bar = ctk.CTkFrame(left_pane, fg_color="transparent")
        path_bar.grid(row=1, column=0, sticky="ew", pady=(0, 5))
        
        self.back_btn = ctk.CTkButton(path_bar, text="↩️ Retour", width=80, command=self.on_back_clicked)
        self.back_btn.pack(side="left", padx=5)
        
        self.path_label = ctk.CTkLabel(path_bar, text="📁 Chemin : racine (/) ", font=ctk.CTkFont(slant="italic"))
        self.path_label.pack(side="left", padx=10)
        
        # Liste Scrollable des Objets
        self.objects_scroll = ctk.CTkScrollableFrame(left_pane, label_text="Dossiers et Fichiers")
        self.objects_scroll.grid(row=2, column=0, sticky="nsew", pady=5)
        
        # Pagination Bar
        self.pag_bar = ctk.CTkFrame(left_pane, fg_color="transparent")
        self.pag_bar.grid(row=3, column=0, sticky="ew", pady=(5, 0))
        
        self.prev_page_btn = ctk.CTkButton(self.pag_bar, text="⬅️ Précédent", width=100, command=self.on_prev_page)
        self.prev_page_btn.pack(side="left", padx=10, pady=5)
        
        self.page_info_label = ctk.CTkLabel(self.pag_bar, text="Page 1")
        self.page_info_label.pack(side="left", expand=True)
        
        self.next_page_btn = ctk.CTkButton(self.pag_bar, text="Suivant ➡️", width=100, command=self.on_next_page)
        self.next_page_btn.pack(side="right", padx=10, pady=5)

        # --- COLONNE DROITE (Actions & Upload) ---
        self.right_pane = ctk.CTkFrame(self.tab_explorer, corner_radius=8, fg_color=("#f1f5f9", "#1e293b"))
        self.right_pane.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=(10, 0), pady=0)
        
        self.refresh_explorer()

    # ----------------- CHARGEMENT EXPLORATEUR -----------------
    def on_bucket_change(self, choice):
        self.active_bucket = choice
        self.current_prefix = ""
        self.continuation_tokens = [""]
        self.current_page = 0
        self.selected_file_key = None
        self.refresh_explorer()

    def on_back_clicked(self):
        """Remonte d'un niveau dans le préfixe."""
        if not self.current_prefix:
            return
        parts = self.current_prefix.rstrip('/').split('/')
        if len(parts) <= 1:
            self.current_prefix = ""
        else:
            self.current_prefix = "/".join(parts[:-1]) + "/"
            
        self.continuation_tokens = [""]
        self.current_page = 0
        self.selected_file_key = None
        self.refresh_explorer()

    def refresh_explorer(self):
        """Recharge la liste des objets selon le bucket et le préfixe actuels."""
        # Vider la liste
        for widget in self.objects_scroll.winfo_children():
            widget.destroy()
            
        if not self.active_bucket:
            lbl = ctk.CTkLabel(self.objects_scroll, text="Veuillez créer ou sélectionner un bucket.")
            lbl.pack(pady=20)
            return

        # Mise à jour du chemin visuel
        display_path = f"racine (/)" if not self.current_prefix else self.current_prefix
        self.path_label.configure(text=f"📁 Chemin : {display_path}")
        
        # Récupération
        current_token = self.continuation_tokens[self.current_page]
        list_kwargs = {
            'Bucket': self.active_bucket,
            'Prefix': self.current_prefix,
            'Delimiter': '/',
            'MaxKeys': 1000
        }
        if current_token:
            list_kwargs['ContinuationToken'] = current_token

        try:
            resp = self.s3_client.list_objects_v2(**list_kwargs)
            
            # Gestion boutons pagination
            next_token = resp.get('NextContinuationToken')
            
            if self.current_page == 0:
                self.prev_page_btn.configure(state="disabled")
            else:
                self.prev_page_btn.configure(state="normal")
                
            if next_token:
                self.next_page_btn.configure(state="normal")
                # Enregistrer le token suivant si pas déjà enregistré
                if len(self.continuation_tokens) <= self.current_page + 1:
                    self.continuation_tokens.append(next_token)
            else:
                self.next_page_btn.configure(state="disabled")
                
            self.page_info_label.configure(text=f"Page {self.current_page + 1}")
            
            # Dossiers virtuels
            folders = []
            if 'CommonPrefixes' in resp:
                for cp in resp['CommonPrefixes']:
                    folders.append(cp['Prefix'])
                    
            # Fichiers
            files = []
            if 'Contents' in resp:
                for obj in resp['Contents']:
                    if obj['Key'] != self.current_prefix:
                        files.append(obj)
                        
            # Affichage
            if not folders and not files:
                lbl = ctk.CTkLabel(self.objects_scroll, text="Ce dossier virtuel est vide.")
                lbl.pack(pady=20)
            else:
                # Créer des headers dans le scrollable frame
                header_frame = ctk.CTkFrame(self.objects_scroll, fg_color="transparent")
                header_frame.pack(fill="x", padx=5, pady=2)
                ctk.CTkLabel(header_frame, text="Nom", font=ctk.CTkFont(weight="bold"), anchor="w", width=300).pack(side="left", padx=5)
                ctk.CTkLabel(header_frame, text="Taille", font=ctk.CTkFont(weight="bold"), anchor="w", width=120).pack(side="left", padx=5)
                ctk.CTkLabel(header_frame, text="Date de modification", font=ctk.CTkFont(weight="bold"), anchor="w", width=200).pack(side="left", padx=5)
                
                # Rendu dossiers
                for f in folders:
                    row = ctk.CTkFrame(self.objects_scroll, height=35)
                    row.pack(fill="x", padx=5, pady=2)
                    
                    folder_name = f[len(self.current_prefix):]
                    
                    # Bouton Dossier
                    btn = ctk.CTkButton(row, text=f"📁 {folder_name}", font=ctk.CTkFont(weight="bold"), anchor="w",
                                         fg_color="transparent", text_color=("#1e293b", "#e2e8f0"), hover_color=("#cbd5e1", "#334155"),
                                         command=lambda p=f: self.on_folder_navigate(p))
                    btn.pack(side="left", fill="x", expand=True, padx=5)
                    
                    # Taille & Date vides
                    ctk.CTkLabel(row, text="-", width=120).pack(side="left", padx=5)
                    ctk.CTkLabel(row, text="-", width=200).pack(side="left", padx=5)
                    
                # Rendu fichiers
                for obj in files:
                    row = ctk.CTkFrame(self.objects_scroll, height=35)
                    row.pack(fill="x", padx=5, pady=2)
                    
                    file_name = obj['Key'][len(self.current_prefix):]
                    
                    # Nom
                    ctk.CTkLabel(row, text=f"📄 {file_name}", anchor="w", font=ctk.CTkFont(size=12)).pack(side="left", fill="x", expand=True, padx=5)
                    # Taille
                    ctk.CTkLabel(row, text=format_size(obj['Size']), width=120).pack(side="left", padx=5)
                    # Date
                    date_str = obj['LastModified'].strftime("%d/%m/%Y %H:%M")
                    ctk.CTkLabel(row, text=date_str, width=200).pack(side="left", padx=5)
                    # Bouton Action
                    btn_act = ctk.CTkButton(row, text="🔍 Actions", width=80, 
                                             command=lambda k=obj['Key']: self.on_file_selected(k))
                    btn_act.pack(side="right", padx=10)

        except Exception as e:
            messagebox.showerror("Erreur de chargement", f"Impossible d'explorer ce répertoire : {str(e)}")
            
        self.refresh_right_pane()

    def on_folder_navigate(self, prefix):
        self.current_prefix = prefix
        self.continuation_tokens = [""]
        self.current_page = 0
        self.selected_file_key = None
        self.refresh_explorer()

    def on_prev_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self.refresh_explorer()

    def on_next_page(self):
        if self.current_page + 1 < len(self.continuation_tokens):
            self.current_page += 1
            self.refresh_explorer()

    # ----------------- ACTIONS SUR UN FICHIER CIBLÉ -----------------
    def on_file_selected(self, key):
        self.selected_file_key = key
        self.refresh_right_pane()

    def refresh_right_pane(self):
        """Met à jour le volet d'actions à droite en fonction du fichier sélectionné."""
        for w in self.right_pane.winfo_children():
            w.destroy()
            
        # Titre Volet Actions
        title = ctk.CTkLabel(self.right_pane, text="⚡ ACTIONS & UPLOAD", font=ctk.CTkFont(family="Outfit", size=16, weight="bold"))
        title.pack(padx=15, pady=(15, 10), anchor="w")
        
        # --- Section 1: Upload (Toujours disponible) ---
        upload_box = ctk.CTkFrame(self.right_pane, fg_color="transparent", border_width=1, border_color="#334155")
        upload_box.pack(fill="x", padx=15, pady=10)
        
        lbl_up = ctk.CTkLabel(upload_box, text="📤 Téléverser un fichier", font=ctk.CTkFont(weight="bold"))
        lbl_up.pack(padx=10, pady=(10, 5), anchor="w")
        
        btn_browse = ctk.CTkButton(upload_box, text="Parcourir & Envoyer...", command=self.handle_upload_file)
        btn_browse.pack(fill="x", padx=10, pady=10)
        
        # --- Section 2: Actions sur Fichier Sélectionné ---
        if not self.selected_file_key:
            info = ctk.CTkLabel(self.right_pane, text="Sélectionnez un fichier pour afficher les actions (téléchargement, partage, versioning, suppression).",
                                wraplength=220, justify="left", font=ctk.CTkFont(size=12, slant="italic"), text_color="#94a3b8")
            info.pack(padx=15, pady=30)
            return
            
        filename = self.selected_file_key.split('/')[-1]
        
        file_info_box = ctk.CTkFrame(self.right_pane, fg_color=("#e2e8f0", "#0f172a"))
        file_info_box.pack(fill="x", padx=15, pady=5)
        
        ctk.CTkLabel(file_info_box, text=f"Fichier : {filename}", wraplength=220, font=ctk.CTkFont(weight="bold"), justify="left").pack(padx=10, pady=5, anchor="w")
        ctk.CTkLabel(file_info_box, text=f"Clef : {self.selected_file_key}", wraplength=220, font=ctk.CTkFont(size=10), justify="left", text_color="#94a3b8").pack(padx=10, pady=(0, 5), anchor="w")
        
        # Action 1: Télécharger directement
        btn_dl = ctk.CTkButton(self.right_pane, text="📥 Télécharger localement", command=self.handle_download_file)
        btn_dl.pack(fill="x", padx=15, pady=5)
        
        # Action 2: URL Partagée (Présignée)
        share_box = ctk.CTkFrame(self.right_pane, fg_color="transparent")
        share_box.pack(fill="x", padx=15, pady=5)
        
        ctk.CTkLabel(share_box, text="🔗 URL de partage présignée :", font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", pady=2)
        
        self.share_duration_var = ctk.StringVar(value="1 Heure")
        duration_menu = ctk.CTkOptionMenu(share_box, values=["1 Heure", "12 Heures", "24 Heures", "7 Jours"], variable=self.share_duration_var)
        duration_menu.pack(fill="x", pady=2)
        
        btn_share = ctk.CTkButton(share_box, text="Générer & Copier l'URL", command=self.handle_generate_url)
        btn_share.pack(fill="x", pady=5)
        
        # Action 3: Versions
        btn_ver = ctk.CTkButton(self.right_pane, text="⏳ Consulter les Versions", fg_color="#0d9488", hover_color="#0f766e", command=self.handle_view_versions)
        btn_ver.pack(fill="x", padx=15, pady=5)
        
        # Action 4: Suppression
        del_box = ctk.CTkFrame(self.right_pane, fg_color="transparent", border_width=1, border_color="#ef4444")
        del_box.pack(fill="x", padx=15, pady=10)
        
        self.confirm_del_var = ctk.BooleanVar(value=False)
        chk_del = ctk.CTkCheckBox(del_box, text="Confirmer la suppression", variable=self.confirm_del_var, text_color="#ef4444", checkbox_height=18, checkbox_width=18)
        chk_del.pack(padx=10, pady=5, anchor="w")
        
        btn_del = ctk.CTkButton(del_box, text="🗑️ Supprimer l'objet", fg_color="#dc2626", hover_color="#b91c1c", command=self.handle_delete_file)
        btn_del.pack(fill="x", padx=10, pady=5)

    # ----------------- LOGIQUE DES BOUTONS DE FICHIERS -----------------
    def handle_upload_file(self):
        filepaths = filedialog.askopenfilenames(title="Sélectionner les fichiers à téléverser")
        if not filepaths:
            return
            
        # Lancement de l'upload asynchrone pour ne pas figer l'IHM
        t = threading.Thread(target=self.thread_upload_files, args=(filepaths,))
        t.start()

    def thread_upload_files(self, filepaths):
        # Création d'une fenêtre de progression temporaire
        progress_win = ctk.CTkToplevel(self)
        progress_win.title("Upload en cours")
        progress_win.geometry("400x150")
        progress_win.grab_set() # Focus exclusif
        
        lbl = ctk.CTkLabel(progress_win, text="Téléversement sur Dell ECS...", font=ctk.CTkFont(weight="bold"))
        lbl.pack(pady=10)
        
        prog_bar = ctk.CTkProgressBar(progress_win, width=300)
        prog_bar.set(0)
        prog_bar.pack(pady=10)
        
        lbl_file = ctk.CTkLabel(progress_win, text="", font=ctk.CTkFont(size=11))
        lbl_file.pack(pady=5)
        
        success_count = 0
        total = len(filepaths)
        
        for idx, path in enumerate(filepaths):
            filename = os.path.basename(path)
            self.after(0, lbl_file.configure, {"text": f"Envoi : {filename} ({idx+1}/{total})"})
            target_key = self.current_prefix + filename
            try:
                self.s3_client.upload_file(path, self.active_bucket, target_key)
                success_count += 1
            except Exception as e:
                self.after(0, messagebox.showerror, "Erreur d'upload", f"Erreur sur {filename} : {str(e)}")
            self.after(0, prog_bar.set, (idx + 1) / total)
            
        progress_win.destroy()
        
        if success_count == total:
            self.after(0, messagebox.showinfo, "Terminé", f"{success_count} fichier(s) téléversé(s) avec succès.")
            self.after(0, self.refresh_explorer)

    def handle_download_file(self):
        if not self.selected_file_key:
            return
        filename = self.selected_file_key.split('/')[-1]
        save_path = filedialog.asksaveasfilename(initialfile=filename, title="Enregistrer sous")
        if not save_path:
            return
            
        # Lancement téléchargement asynchrone
        t = threading.Thread(target=self.thread_download_file, args=(self.selected_file_key, save_path))
        t.start()

    def thread_download_file(self, key, save_path):
        progress_win = ctk.CTkToplevel(self)
        progress_win.title("Téléchargement")
        progress_win.geometry("400x120")
        progress_win.grab_set()
        
        lbl = ctk.CTkLabel(progress_win, text=f"Téléchargement de {os.path.basename(key)}...", font=ctk.CTkFont(weight="bold"))
        lbl.pack(pady=10)
        
        prog_bar = ctk.CTkProgressBar(progress_win, width=300)
        prog_bar.set(0)
        prog_bar.pack(pady=10)
        
        try:
            # Télécharger avec progression
            self.s3_client.download_file(self.active_bucket, key, save_path)
            prog_bar.set(1.0)
            self.after(0, messagebox.showinfo, "Terminé", "Téléchargement terminé avec succès.")
        except Exception as e:
            self.after(0, messagebox.showerror, "Erreur", f"Erreur de téléchargement : {str(e)}")
            
        progress_win.destroy()

    def handle_generate_url(self):
        duration_seconds = {
            "1 Heure": 3600,
            "12 Heures": 43200,
            "24 Heures": 86400,
            "7 Jours": 604800
        }
        choice = self.share_duration_var.get()
        seconds = duration_seconds[choice]
        try:
            url = self.s3_client.generate_presigned_url(
                'get_object',
                Params={'Bucket': self.active_bucket, 'Key': self.selected_file_key},
                ExpiresIn=seconds
            )
            # Copier dans le presse-papier
            self.clipboard_clear()
            self.clipboard_append(url)
            messagebox.showinfo("URL générée", f"L'URL présignée a été générée avec succès (durée : {choice}) et copiée dans le presse-papiers !")
        except Exception as e:
            messagebox.showerror("Erreur de partage", f"Impossible de générer l'URL : {str(e)}")

    def handle_delete_file(self):
        if not self.confirm_del_var.get():
            messagebox.showwarning("Confirmation requise", "Veuillez cocher la case de confirmation pour supprimer le fichier.")
            return
            
        try:
            self.s3_client.delete_object(Bucket=self.active_bucket, Key=self.selected_file_key)
            messagebox.showinfo("Supprimé", "L'objet a été supprimé.")
            self.selected_file_key = None
            self.refresh_explorer()
        except Exception as e:
            messagebox.showerror("Erreur de suppression", f"Impossible de supprimer l'objet : {str(e)}")

    def handle_view_versions(self):
        """Affiche les versions de l'objet sélectionné dans une fenêtre modale."""
        key = self.selected_file_key
        try:
            versions_resp = self.s3_client.list_object_versions(Bucket=self.active_bucket, Prefix=key)
            versions = versions_resp.get('Versions', [])
            delete_markers = versions_resp.get('DeleteMarkers', [])
        except Exception as e:
            messagebox.showerror("Erreur", f"Impossible de lire les versions (Le versioning est-il actif ?) : {str(e)}")
            return
            
        v_win = ctk.CTkToplevel(self)
        v_win.title(f"Versions de {key.split('/')[-1]}")
        v_win.geometry("650x450")
        v_win.grab_set()
        
        lbl = ctk.CTkLabel(v_win, text=f"Historique des versions : {key.split('/')[-1]}", font=ctk.CTkFont(size=14, weight="bold"))
        lbl.pack(pady=10)
        
        v_scroll = ctk.CTkScrollableFrame(v_win, width=600, height=350)
        v_scroll.pack(padx=15, pady=10, fill="both", expand=True)
        
        # Regrouper
        all_v = []
        for v in versions:
            if v['Key'] == key:
                all_v.append({
                    "id": v['VersionId'], "date": v['LastModified'], "size": v['Size'],
                    "latest": v.get('IsLatest', False), "type": "Version physique"
                })
        for dm in delete_markers:
            if dm['Key'] == key:
                all_v.append({
                    "id": dm['VersionId'], "date": dm['LastModified'], "size": "Marqueur de suppression",
                    "latest": dm.get('IsLatest', False), "type": "Delete Marker"
                })
                
        if not all_v:
            ctk.CTkLabel(v_scroll, text="Aucune version disponible pour cette clé.").pack(pady=30)
            return
            
        for idx, entry in enumerate(all_v):
            card = ctk.CTkFrame(v_scroll)
            card.pack(fill="x", padx=5, pady=5)
            
            latest_txt = " 🌟 (Courante)" if entry['latest'] else ""
            date_str = entry['date'].strftime("%d/%m/%Y %H:%M:%S")
            
            lbl_title = ctk.CTkLabel(card, text=f"Version du {date_str} {latest_txt}", font=ctk.CTkFont(weight="bold"), anchor="w")
            lbl_title.pack(padx=10, pady=5, anchor="w")
            
            lbl_id = ctk.CTkLabel(card, text=f"Version ID : {entry['id']} | Type : {entry['type']}", font=ctk.CTkFont(size=11), text_color="#94a3b8")
            lbl_id.pack(padx=10, anchor="w")
            
            lbl_sz = ctk.CTkLabel(card, text=f"Taille : {format_size(entry['size'])}" if entry['type'] == "Version physique" else "Type : Marqueur de suppression", font=ctk.CTkFont(size=11))
            lbl_sz.pack(padx=10, pady=(0, 5), anchor="w")
            
            # Actions par version
            action_bar = ctk.CTkFrame(card, fg_color="transparent")
            action_bar.pack(fill="x", padx=10, pady=5)
            
            if entry['type'] == "Version physique":
                btn_dl_v = ctk.CTkButton(
                    action_bar, text="📥 Télécharger cette version", width=160, font=ctk.CTkFont(size=11),
                    command=lambda i=entry['id']: self.download_version_object(key, i)
                )
                btn_dl_v.pack(side="left", padx=5)
                
            btn_del_v = ctk.CTkButton(
                action_bar, text="🗑️ Purger", width=100, fg_color="#dc2626", hover_color="#b91c1c", font=ctk.CTkFont(size=11),
                command=lambda i=entry['id'], w=v_win: self.purge_version_object(key, i, w)
            )
            btn_del_v.pack(side="right", padx=5)

    def download_version_object(self, key, version_id):
        save_path = filedialog.asksaveasfilename(initialfile=key.split('/')[-1], title="Enregistrer la version sous")
        if not save_path:
            return
            
        t = threading.Thread(target=self.thread_download_version_file, args=(key, version_id, save_path))
        t.start()

    def thread_download_version_file(self, key, version_id, save_path):
        try:
            self.s3_client.download_file(self.active_bucket, key, save_path, ExtraArgs={'VersionId': version_id})
            self.after(0, messagebox.showinfo, "Terminé", "Version téléchargée avec succès.")
        except Exception as e:
            self.after(0, messagebox.showerror, "Erreur", f"Échec du téléchargement de la version : {str(e)}")

    def purge_version_object(self, key, version_id, win):
        confirm = messagebox.askyesno("Confirmation", f"Voulez-vous supprimer DÉFINITIVEMENT cette version ? Cette action est irréversible.")
        if not confirm:
            return
        try:
            self.s3_client.delete_object(Bucket=self.active_bucket, Key=key, VersionId=version_id)
            messagebox.showinfo("Purgé", "La version a été définitivement supprimée.")
            win.destroy()
            self.refresh_explorer()
        except Exception as e:
            messagebox.showerror("Erreur de purge", f"Impossible de purger la version : {str(e)}")

    # ----------------- ONGLET 2 : AUDIT & VOLUME -----------------
    def init_audit_tab(self):
        self.tab_audit.grid_columnconfigure(0, weight=1)
        
        # Description
        lbl = ctk.CTkLabel(self.tab_audit, text="📊 Calculateur d'espace asynchrone", font=ctk.CTkFont(family="Outfit", size=18, weight="bold"))
        lbl.pack(pady=(20, 5), anchor="w", padx=20)
        
        desc = ctk.CTkLabel(self.tab_audit, text="Scannez l'arborescence pour calculer le poids total et le nombre d'objets.", font=ctk.CTkFont(size=12), text_color="#94a3b8")
        desc.pack(pady=(0, 20), anchor="w", padx=20)
        
        # Périmètre
        scope_box = ctk.CTkFrame(self.tab_audit, fg_color="transparent")
        scope_box.pack(anchor="w", padx=20, pady=5)
        
        self.audit_scope_var = ctk.StringVar(value="Bucket")
        r1 = ctk.CTkRadioButton(scope_box, text="Bucket entier", variable=self.audit_scope_var, value="Bucket")
        r1.pack(side="left", padx=10)
        r2 = ctk.CTkRadioButton(scope_box, text="Dossier courant uniquement", variable=self.audit_scope_var, value="Dossier")
        r2.pack(side="left", padx=10)
        
        # Lancement
        btn_box = ctk.CTkFrame(self.tab_audit, fg_color="transparent")
        btn_box.pack(anchor="w", padx=20, pady=15)
        
        self.btn_run_audit = ctk.CTkButton(btn_box, text="🔍 Lancer le Scan d'Audit", command=self.handle_run_audit)
        self.btn_run_audit.pack(side="left")
        
        # Zone de progression
        self.progress_frame = ctk.CTkFrame(self.tab_audit, fg_color="transparent")
        self.progress_lbl = ctk.CTkLabel(self.progress_frame, text="Progression du scan...", font=ctk.CTkFont(weight="bold"))
        self.progress_lbl.pack(pady=5, anchor="w")
        
        self.audit_progress_bar = ctk.CTkProgressBar(self.progress_frame, width=400)
        self.audit_progress_bar.set(0)
        self.audit_progress_bar.pack(pady=5, anchor="w")
        
        self.progress_details = ctk.CTkLabel(self.progress_frame, text="", font=ctk.CTkFont(size=11))
        self.progress_details.pack(pady=2, anchor="w")
        
        # Cartes de résultats KPI
        self.result_kpi_frame = ctk.CTkFrame(self.tab_audit, fg_color="transparent")
        
        # Rendu à la demande
        self.kpi_total_size = self.create_kpi_card(self.result_kpi_frame, "Volume total", "-")
        self.kpi_total_size.grid(row=0, column=0, padx=10, pady=10)
        
        self.kpi_total_files = self.create_kpi_card(self.result_kpi_frame, "Nombre d'objets", "-")
        self.kpi_total_files.grid(row=0, column=1, padx=10, pady=10)
        
        self.kpi_date = self.create_kpi_card(self.result_kpi_frame, "Date de l'audit", "-")
        self.kpi_date.grid(row=0, column=2, padx=10, pady=10)

    def create_kpi_card(self, parent, label, value):
        card = ctk.CTkFrame(parent, width=220, height=120, border_width=1, border_color="#38bdf8")
        card.pack_propagate(False)
        
        lbl = ctk.CTkLabel(card, text=label.upper(), font=ctk.CTkFont(size=10, weight="bold"), text_color="#94a3b8")
        lbl.pack(pady=(15, 5))
        
        val = ctk.CTkLabel(card, text=value, font=ctk.CTkFont(size=20, weight="bold"), text_color="#38bdf8")
        val.pack(pady=5)
        
        # Conserver une référence au widget de valeur pour mise à jour ultérieure
        card.val_widget = val
        return card

    def handle_run_audit(self):
        if not self.active_bucket:
            return
            
        scope = self.audit_scope_var.get()
        prefix = self.current_prefix if scope == "Dossier" else ""
        
        self.btn_run_audit.configure(state="disabled")
        self.result_kpi_frame.pack_forget()
        self.progress_frame.pack(padx=20, pady=15, fill="x")
        self.audit_progress_bar.set(0)
        
        self.audit_status = "running"
        self.audit_progress = {"objects": 0, "size": 0, "current_key": ""}
        
        # Lancement thread
        t = threading.Thread(target=self.thread_run_audit, args=(prefix,))
        t.start()
        
        # Démarrage de la boucle tkinter .after pour mettre à jour l'IHM
        self.after(200, self.update_audit_ui)

    def thread_run_audit(self, prefix):
        try:
            paginator = self.s3_client.get_paginator('list_objects_v2')
            op_params = {'Bucket': self.active_bucket}
            if prefix:
                op_params['Prefix'] = prefix
                
            page_iterator = paginator.paginate(**op_params)
            
            count = 0
            size = 0
            
            for page in page_iterator:
                if 'Contents' in page:
                    for obj in page['Contents']:
                        count += 1
                        size += obj['Size']
                        if count % 100 == 0:
                            self.audit_progress = {
                                "objects": count,
                                "size": size,
                                "current_key": obj['Key']
                            }
                else:
                    break
                    
            self.audit_result = {
                "size": size,
                "objects": count,
                "date": datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            }
            self.audit_status = "completed"
        except Exception as e:
            self.audit_result = {"error": str(e)}
            self.audit_status = "completed"

    def update_audit_ui(self):
        """Met à jour l'interface tkinter à partir de l'état partagé par le thread."""
        if self.audit_status == "running":
            progress = self.audit_progress
            self.progress_details.configure(
                text=f"Objets : {progress['objects']:,} | Taille : {format_size(progress['size'])}\nClef : {progress['current_key'][:50]}..."
            )
            # Osciller la barre de progression (indéterminée)
            current_bar = self.audit_progress_bar.get()
            self.audit_progress_bar.set((current_bar + 0.05) % 1.0)
            
            # Replanifier
            self.after(200, self.update_audit_ui)
        elif self.audit_status == "completed":
            self.btn_run_audit.configure(state="normal")
            self.progress_frame.pack_forget()
            
            res = self.audit_result
            if "error" in res:
                messagebox.showerror("Erreur d'audit", f"Le scan a échoué : {res['error']}")
            else:
                # Mettre à jour les KPI
                self.kpi_total_size.val_widget.configure(text=format_size(res['size']))
                self.kpi_total_files.val_widget.configure(text=f"{res['objects']:,}")
                self.kpi_date.val_widget.configure(text=res['date'])
                
                # Afficher le frame KPI
                self.result_kpi_frame.pack(padx=20, pady=15, fill="x")

    # ----------------- ONGLET 3 : CYCLE DE VIE (LIFECYCLE) -----------------
    def init_lifecycle_tab(self):
        self.tab_lifecycle.grid_columnconfigure(0, weight=3) # Règles actives
        self.tab_lifecycle.grid_columnconfigure(1, weight=2) # Formulaire ajout
        self.tab_lifecycle.grid_rowconfigure(1, weight=1)
        
        # --- COLONNE GAUCHE (Liste des règles) ---
        left_pane = ctk.CTkFrame(self.tab_lifecycle, fg_color="transparent")
        left_pane.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=10)
        left_pane.grid_columnconfigure(0, weight=1)
        left_pane.grid_rowconfigure(1, weight=1)
        
        ctk.CTkLabel(left_pane, text="⏳ Règles de Cycle de vie actives", font=ctk.CTkFont(family="Outfit", size=18, weight="bold")).grid(row=0, column=0, sticky="w", pady=5)
        
        self.lifecycle_scroll = ctk.CTkScrollableFrame(left_pane, label_text="Règles configurées")
        self.lifecycle_scroll.grid(row=1, column=0, sticky="nsew", pady=10)
        
        # Bouton charger
        btn_refresh = ctk.CTkButton(left_pane, text="🔄 Actualiser les règles", command=self.load_lifecycle_rules)
        btn_refresh.grid(row=2, column=0, sticky="w", pady=5)
        
        # --- COLONNE DROITE (Ajout d'une règle) ---
        right_pane = ctk.CTkFrame(self.tab_lifecycle, corner_radius=8, fg_color=("#f1f5f9", "#1e293b"))
        right_pane.grid(row=0, column=1, sticky="nsew", padx=(10, 0), pady=10)
        
        ctk.CTkLabel(right_pane, text="➕ Ajouter une Règle", font=ctk.CTkFont(family="Outfit", size=16, weight="bold")).pack(padx=15, pady=(15, 10), anchor="w")
        
        # Formulaire
        lbl_id = ctk.CTkLabel(right_pane, text="Identifiant unique de la règle (ID) :", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_id.pack(padx=15, pady=(5, 2), anchor="w")
        self.lf_id_entry = ctk.CTkEntry(right_pane, placeholder_text="Ex: purge-logs-30j")
        self.lf_id_entry.pack(fill="x", padx=15, pady=5)
        
        lbl_pref = ctk.CTkLabel(right_pane, text="Préfixe ciblé (Dossier, laisser vide pour tout le bucket) :", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_pref.pack(padx=15, pady=(5, 2), anchor="w")
        self.lf_prefix_entry = ctk.CTkEntry(right_pane, placeholder_text="Ex: logs/")
        self.lf_prefix_entry.pack(fill="x", padx=15, pady=5)
        
        lbl_days = ctk.CTkLabel(right_pane, text="Nombre de jours avant suppression automatique :", font=ctk.CTkFont(size=11, weight="bold"))
        lbl_days.pack(padx=15, pady=(5, 2), anchor="w")
        self.lf_days_entry = ctk.CTkEntry(right_pane, placeholder_text="Ex: 30")
        self.lf_days_entry.insert(0, "30")
        self.lf_days_entry.pack(fill="x", padx=15, pady=5)
        
        # Versioning options
        self.lf_noncurrent_var = ctk.BooleanVar(value=False)
        self.lf_noncurrent_chk = ctk.CTkCheckBox(right_pane, text="Expirer les anciennes versions (Versioning)", variable=self.lf_noncurrent_var, command=self.toggle_lf_noncurrent)
        self.lf_noncurrent_chk.pack(padx=15, pady=10, anchor="w")
        
        self.lbl_noncurrent_days = ctk.CTkLabel(right_pane, text="Jours avant expiration des anciennes versions :", font=ctk.CTkFont(size=11, weight="bold"))
        self.lf_noncurrent_days_entry = ctk.CTkEntry(right_pane, placeholder_text="Ex: 15")
        self.lf_noncurrent_days_entry.insert(0, "15")
        
        btn_save = ctk.CTkButton(right_pane, text="Enregistrer la Règle", command=self.handle_save_lifecycle_rule)
        btn_save.pack(fill="x", padx=15, pady=20)
        
        # Premier chargement
        self.load_lifecycle_rules()

    def toggle_lf_noncurrent(self):
        if self.lf_noncurrent_var.get():
            self.lbl_noncurrent_days.pack(padx=15, pady=(5, 2), anchor="w")
            self.lf_noncurrent_days_entry.pack(fill="x", padx=15, pady=5)
        else:
            self.lbl_noncurrent_days.pack_forget()
            self.lf_noncurrent_days_entry.pack_forget()

    def load_lifecycle_rules(self):
        """Récupère et affiche les règles de cycle de vie du bucket actif."""
        for w in self.lifecycle_scroll.winfo_children():
            w.destroy()
            
        if not self.active_bucket:
            lbl = ctk.CTkLabel(self.lifecycle_scroll, text="Aucun bucket sélectionné.")
            lbl.pack(pady=20)
            return
            
        try:
            resp = self.s3_client.get_bucket_lifecycle_configuration(Bucket=self.active_bucket)
            rules = resp.get('Rules', [])
        except ClientError as e:
            if e.response['Error']['Code'] == 'NoSuchLifecycleConfiguration':
                rules = []
            else:
                lbl = ctk.CTkLabel(self.lifecycle_scroll, text=f"Erreur de lecture : {e.response['Error']['Message']}", text_color="#ef4444")
                lbl.pack(pady=20)
                return
        except Exception as e:
            lbl = ctk.CTkLabel(self.lifecycle_scroll, text=f"Erreur : {str(e)}", text_color="#ef4444")
            lbl.pack(pady=20)
            return

        if not rules:
            lbl = ctk.CTkLabel(self.lifecycle_scroll, text="Aucune règle de cycle de vie active sur ce bucket.")
            lbl.pack(pady=20)
            return
            
        # Rendu des règles
        for rule in rules:
            rule_id = rule.get('ID', 'Sans ID')
            status = rule.get('Status', 'Disabled')
            status_color = "#10b981" if status == "Enabled" else "#ef4444"
            status_text = "🟢 Actif" if status == "Enabled" else "🔴 Inactif"
            prefix_filter = rule.get('Filter', {}).get('Prefix', 'Tout le bucket')
            
            card = ctk.CTkFrame(self.lifecycle_scroll)
            card.pack(fill="x", padx=5, pady=5)
            
            lbl_title = ctk.CTkLabel(card, text=f"Règle : {rule_id} ({status_text})", font=ctk.CTkFont(weight="bold"), text_color=status_color, anchor="w")
            lbl_title.pack(padx=10, pady=5, anchor="w")
            
            lbl_details = ctk.CTkLabel(card, text=f"Préfixe cible : {prefix_filter}", font=ctk.CTkFont(size=11), text_color="#94a3b8", anchor="w")
            lbl_details.pack(padx=10, anchor="w")
            
            expiration = rule.get('Expiration', {})
            if 'Days' in expiration:
                lbl_exp = ctk.CTkLabel(card, text=f"Expiration : Suppression après {expiration['Days']} jours", font=ctk.CTkFont(size=11), anchor="w")
                lbl_exp.pack(padx=10, anchor="w")
            elif 'Date' in expiration:
                lbl_exp = ctk.CTkLabel(card, text=f"Expiration : Suppression planifiée le {expiration['Date']}", font=ctk.CTkFont(size=11), anchor="w")
                lbl_exp.pack(padx=10, anchor="w")
                
            noncurrent = rule.get('NoncurrentVersionExpiration', {})
            if noncurrent:
                lbl_nc = ctk.CTkLabel(card, text=f"Version non courante : Suppression après {noncurrent.get('NoncurrentDays')} jours", font=ctk.CTkFont(size=11), anchor="w")
                lbl_nc.pack(padx=10, anchor="w")
                
            # Bouton de suppression
            btn_del = ctk.CTkButton(
                card, text="🗑️ Supprimer la règle", width=120, fg_color="#dc2626", hover_color="#b91c1c", font=ctk.CTkFont(size=11),
                command=lambda rid=rule_id, rls=rules: self.delete_lifecycle_rule(rid, rls)
            )
            btn_del.pack(padx=10, pady=10, anchor="e")

    def delete_lifecycle_rule(self, rule_id, current_rules):
        confirm = messagebox.askyesno("Confirmation", f"Voulez-vous supprimer la règle '{rule_id}' ?")
        if not confirm:
            return
            
        try:
            # Filtrer la règle
            new_rules = [r for r in current_rules if r.get('ID') != rule_id]
            if new_rules:
                self.s3_client.put_bucket_lifecycle_configuration(
                    Bucket=self.active_bucket,
                    LifecycleConfiguration={'Rules': new_rules}
                )
            else:
                self.s3_client.delete_bucket_lifecycle_configuration(Bucket=self.active_bucket)
                
            messagebox.showinfo("Succès", "La règle a été supprimée.")
            self.load_lifecycle_rules()
        except Exception as e:
            messagebox.showerror("Erreur de suppression", f"Échec de la suppression de la règle : {str(e)}")

    def handle_save_lifecycle_rule(self):
        rule_id = self.lf_id_entry.get().strip()
        prefix = self.lf_prefix_entry.get().strip()
        days_str = self.lf_days_entry.get().strip()
        
        if not rule_id or not days_str:
            messagebox.showerror("Champs requis", "Veuillez saisir un identifiant et un nombre de jours d'expiration.")
            return
            
        try:
            days = int(days_str)
        except ValueError:
            messagebox.showerror("Erreur numérique", "Le nombre de jours doit être un entier.")
            return
            
        # Préparer la nouvelle règle
        rule_def = {
            'ID': rule_id,
            'Status': 'Enabled',
            'Filter': {
                'Prefix': prefix
            },
            'Expiration': {
                'Days': days
            }
        }
        
        if self.lf_noncurrent_var.get():
            nc_days_str = self.lf_noncurrent_days_entry.get().strip()
            try:
                nc_days = int(nc_days_str)
                rule_def['NoncurrentVersionExpiration'] = {'NoncurrentDays': nc_days}
            except ValueError:
                messagebox.showerror("Erreur numérique", "Le nombre de jours d'expiration non-courant doit être un entier.")
                return
                
        # Récupérer les règles existantes pour fusionner
        try:
            resp = self.s3_client.get_bucket_lifecycle_configuration(Bucket=self.active_bucket)
            existing_rules = resp.get('Rules', [])
        except ClientError as e:
            if e.response['Error']['Code'] == 'NoSuchLifecycleConfiguration':
                existing_rules = []
            else:
                messagebox.showerror("Erreur", f"Erreur de lecture : {e.response['Error']['Message']}")
                return
        except Exception as e:
            messagebox.showerror("Erreur", str(e))
            return
            
        # Remplacer la règle si elle possède le même ID, sinon l'ajouter
        updated_rules = [r for r in existing_rules if r.get('ID') != rule_id]
        updated_rules.append(rule_def)
        
        try:
            self.s3_client.put_bucket_lifecycle_configuration(
                Bucket=self.active_bucket,
                LifecycleConfiguration={'Rules': updated_rules}
            )
            messagebox.showinfo("Succès", f"Règle '{rule_id}' enregistrée avec succès !")
            # Vider formulaire
            self.lf_id_entry.delete(0, 'end')
            self.lf_prefix_entry.delete(0, 'end')
            
            self.load_lifecycle_rules()
        except Exception as e:
            messagebox.showerror("Erreur de sauvegarde", f"Impossible d'enregistrer la règle : {str(e)}")

# ----------------- LANCEMENT DE L'APPLICATION -----------------
if __name__ == "__main__":
    app = DellECSManagerApp()
    app.mainloop()
