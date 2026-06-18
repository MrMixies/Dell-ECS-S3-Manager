# 💾 Dell ECS S3 Manager (Interface Bureau)

Cette application de bureau légère, moderne et centralisée (Single Page Application / GUI) est conçue avec **CustomTkinter** pour aider les administrateurs et équipes IT à gérer, monitorer et auditer les buckets stockés sur le cluster **Dell ECS** via l'API S3 standard.

Cette version utilise l'**Option A** (IHM Bureau native Modernisée), ce qui évite toute dépendance à des paquets lourds nécessitant une compilation C++ (tels que pandas ou pyarrow requis par Streamlit). Elle s'installe ainsi instantanément et fonctionne de manière transparente sur tous les environnements Python (y compris les versions 32-bit de Windows).

## 🚀 Fonctionnalités Clés
- **Multi-Tenancy** : Authentification dynamique par saisie ou sélection automatique de vos profils locaux depuis `~/.aws/credentials`.
- **Explorateur Virtuel** : Navigation par arborescence (gestion des préfixes S3 `/`) avec pagination (Lazy Loading) à 1000 objets par page pour éviter tout ralentissement de l'interface.
- **Opérations Fichiers** : Téléversement (Upload) et Téléchargement (Download) directs en tâche de fond avec boîtes de dialogue système natives et barre de progression dynamique.
- **Partage Sécurisé** : Génération d'URLs de téléchargement présignées (durées : 1h, 12h, 24h, 7j) copiées d'un clic dans le presse-papiers.
- **Gestion du Versioning** : Visualisation de l'historique des versions (et Delete Markers), téléchargement de versions spécifiques ou purge définitive.
- **Audit & Volume (Asynchrone)** : Calcul asynchrone dans un thread séparé (compteur d'objets, volume cumulé en Go/To) pour éviter tout gel de l'IHM.
- **Cycle de Vie (Lifecycle Rules)** : Consultation, ajout (avec gestion des versions non courantes) et suppression de règles d'expiration d'objets.

---

## 🔧 Installation & Lancement

### 1. Prérequis
- Python 3.8 ou supérieur installé (compatible avec les versions 32-bit et 64-bit sous Windows).

### 2. Installer les dépendances
Exécutez la commande suivante dans votre terminal (invite de commandes ou PowerShell) pour installer les paquets pur Python légers requis :
```bash
pip install -r requirements.txt
```

### 3. Lancer l'application
Démarrez l'application graphique de bureau :
```bash
python app.py
```

---

## 🌐 Configuration Réseau & Sécurité

### Ports Dell ECS
Assurez-vous que les flux réseau sont ouverts entre votre machine locale et les nœuds du cluster Dell ECS sur les ports standard :
- **Port HTTP** : `9020`
- **Port HTTPS** : `9021` *(Hautement recommandé pour sécuriser le transit des clés d'accès)*

### Sécurité des Données
- **Zéro Stockage Serveur** : Les clés d'accès (`Access Key` et `Secret Key`) sont conservées uniquement en mémoire vive pendant l'exécution de l'IHM de bureau.
- **Isolation Réseau** : Les flux réseaux (boto3) vont directement de votre machine vers le cluster Dell ECS, sans aucun rebond ou serveur tiers.

### Certificats SSL auto-signés
Si votre entreprise utilise des certificats SSL auto-signés sur le cluster Dell ECS, décochez la case **"Vérifier les certificats SSL"** lors de la connexion. Les avertissements de sécurité de la bibliothèque `urllib3` sont automatiquement masqués pour conserver une interface propre.
