// Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
'use strict';
// Change Language. Translations cover navigation, every dashboard group, tool name
// and description, and common controls. A MutationObserver translates exact matches
// of known interface text as views render; anything without a translation stays in
// English. File names, code, form values and website content are never touched.

const LANGUAGES = {en: 'English', fr: 'Français', sw: 'Kiswahili'};

const T = {fr: {}, sw: {}};
function add(english, fr, sw) { T.fr[english] = fr; T.sw[english] = sw; }

// Shell and common controls
[['Dashboard', 'Tableau de bord', 'Dashibodi'], ['Hosting Accounts', 'Comptes d’hébergement', 'Akaunti za upangishaji'],
 ['File Manager', 'Gestionnaire de fichiers', 'Kidhibiti faili'], ['Domains', 'Domaines', 'Vikoa'], ['Preferences', 'Préférences', 'Mapendeleo'],
 ['Log out', 'Se déconnecter', 'Toka'], ['Notifications', 'Notifications', 'Arifa'], ['Jobs', 'Tâches', 'Kazi'], ['Cancel', 'Annuler', 'Ghairi'],
 ['Confirm', 'Confirmer', 'Thibitisha'], ['Confirm action', 'Confirmer l’action', 'Thibitisha kitendo'], ['Sign in', 'Se connecter', 'Ingia'],
 ['Sign in to your account', 'Connectez-vous à votre compte', 'Ingia kwenye akaunti yako'], ['Username', 'Nom d’utilisateur', 'Jina la mtumiaji'],
 ['Password', 'Mot de passe', 'Nenosiri'], ['Skip to content', 'Aller au contenu', 'Ruka hadi maudhui'], ['Refresh', 'Actualiser', 'Onyesha upya'],
 ['Save', 'Enregistrer', 'Hifadhi'], ['Delete', 'Supprimer', 'Futa'], ['Remove', 'Retirer', 'Ondoa'], ['Create', 'Créer', 'Unda'],
 ['Edit', 'Modifier', 'Hariri'], ['Back', 'Retour', 'Rudi'], ['Download', 'Télécharger', 'Pakua'], ['Upload', 'Envoyer', 'Pakia'],
 ['Website', 'Site web', 'Tovuti'], ['Choose a domain', 'Choisissez un domaine', 'Chagua kikoa'], ['Mailbox', 'Boîte aux lettres', 'Sanduku la barua'],
 ['Choose a mailbox', 'Choisissez une boîte aux lettres', 'Chagua sanduku la barua'], ['Loading…', 'Chargement…', 'Inapakia…'],
 ['No records yet.', 'Aucun enregistrement.', 'Bado hakuna rekodi.'], ['Planned', 'Prévu', 'Imepangwa'], ['Open all', 'Tout ouvrir', 'Fungua zote'],
 ['Close all', 'Tout fermer', 'Funga zote'], ['Clear search', 'Effacer la recherche', 'Futa utafutaji'], ['Apply', 'Appliquer', 'Tekeleza'],
 ['Change password', 'Changer le mot de passe', 'Badilisha nenosiri'], ['Password generator', 'Générateur de mots de passe', 'Kitengeneza nenosiri'],
 ['Password (again)', 'Mot de passe (confirmation)', 'Nenosiri (tena)'], ['Return to tools', 'Retour aux outils', 'Rudi kwenye zana'],
 ['Back to the dashboard', 'Retour au tableau de bord', 'Rudi kwenye dashibodi'], ['General information', 'Informations générales', 'Taarifa za jumla'],
 ['Statistics', 'Statistiques', 'Takwimu'], ['Current user', 'Utilisateur actuel', 'Mtumiaji wa sasa'], ['Account', 'Compte', 'Akaunti'],
 ['Hosting package', 'Forfait d’hébergement', 'Kifurushi cha upangishaji'], ['Primary domain', 'Domaine principal', 'Kikoa kikuu'],
 ['Email accounts', 'Comptes de messagerie', 'Akaunti za barua pepe'], ['Processes', 'Processus', 'Michakato'],
 ['Home directory', 'Répertoire personnel', 'Saraka ya nyumbani'], ['Last login IP', 'IP de dernière connexion', 'IP ya kuingia mwisho'],
 ['Disk usage', 'Utilisation du disque', 'Matumizi ya diski'], ['Language', 'Langue', 'Lugha'], ['Status', 'État', 'Hali'],
 ['Time', 'Heure', 'Muda'], ['Size', 'Taille', 'Ukubwa'], ['Name', 'Nom', 'Jina'], ['Type', 'Type', 'Aina'], ['Actions', 'Actions', 'Vitendo'],
 ['Folder', 'Dossier', 'Folda'], ['File', 'Fichier', 'Faili'], ['Address', 'Adresse', 'Anwani'], ['Description', 'Description', 'Maelezo'],
 ['Enabled', 'Activé', 'Imewashwa'], ['Off', 'Désactivé', 'Imezimwa'], ['On', 'Activé', 'Imewashwa'], ['Never', 'Jamais', 'Kamwe'],
 ['Limits', 'Limites', 'Vikomo'], ['Connect', 'Connexion', 'Unganisha'], ['Recent events', 'Événements récents', 'Matukio ya hivi karibuni'],
 ['Add repository', 'Ajouter un dépôt', 'Ongeza hazina'], ['Deploy key', 'Clé de déploiement', 'Ufunguo wa kusambaza'],
 ['Create deploy key', 'Créer une clé de déploiement', 'Unda ufunguo wa kusambaza'], ['Held messages', 'Messages retenus', 'Ujumbe uliozuiliwa'],
 ['Top pages', 'Pages les plus vues', 'Kurasa maarufu'], ['Top referrers', 'Principaux référents', 'Wanaoelekeza zaidi'],
 ['Browsers', 'Navigateurs', 'Vivinjari'], ['Responses', 'Réponses', 'Majibu'], ['Unique visitors per day', 'Visiteurs uniques par jour', 'Wageni wa kipekee kwa siku'],
 ['Page views per day', 'Pages vues par jour', 'Kurasa zilizotazamwa kwa siku'], ['Memory', 'Mémoire', 'Kumbukumbu'],
 ['All websites per day', 'Tous les sites par jour', 'Tovuti zote kwa siku'], ['Blocks', 'Blocs', 'Vipande'], ['Theme', 'Thème', 'Mandhari'],
 ['Preview', 'Aperçu', 'Hakiki'], ['Template', 'Modèle', 'Kiolezo'], ['Accent color', 'Couleur d’accent', 'Rangi ya msisitizo'], ['Font', 'Police', 'Fonti'],
 ['Page', 'Page', 'Ukurasa'], ['Page title', 'Titre de la page', 'Kichwa cha ukurasa'], ['Add page', 'Ajouter une page', 'Ongeza ukurasa'],
 ['Delete page', 'Supprimer la page', 'Futa ukurasa'], ['Save draft', 'Enregistrer le brouillon', 'Hifadhi rasimu'], ['Publish page', 'Publier la page', 'Chapisha ukurasa'],
 ['Publish index.html', 'Publier index.html', 'Chapisha index.html'], ['Customize in Website Builder', 'Personnaliser dans le créateur de sites', 'Badilisha katika Kijenzi cha Tovuti'],
 ['Back up', 'Sauvegarder', 'Hifadhi nakala'], ['Restore', 'Restaurer', 'Rejesha'], ['Website files', 'Fichiers du site', 'Faili za tovuti'],
 ['A database', 'Une base de données', 'Hifadhidata'], ['Email and full account', 'E-mails et compte complet', 'Barua pepe na akaunti nzima'],
 ['Start again', 'Recommencer', 'Anza tena'], ['Choose', 'Choisir', 'Chagua'], ['Select', 'Sélectionner', 'Teua'], ['Finish', 'Terminer', 'Maliza'],
 ['Display language', 'Langue d’affichage', 'Lugha ya kuonyesha'], ['Invoices', 'Factures', 'Ankara'], ['Plans', 'Formules', 'Mipango'],
 ['Payments', 'Paiements', 'Malipo'], ['Amount', 'Montant', 'Kiasi'], ['Due', 'Échéance', 'Tarehe ya kulipa'], ['Paid', 'Payée', 'Imelipwa'],
 ['Unpaid', 'Impayée', 'Haijalipwa'], ['Overdue', 'En retard', 'Imechelewa'], ['Cancelled', 'Annulée', 'Imeghairiwa'], ['Total', 'Total', 'Jumla'],
 ['Expand all', 'Tout déplier', 'Fungua zote'], ['Collapse all', 'Tout replier', 'Kunja zote'], ['Hosting account', 'Compte d’hébergement', 'Akaunti ya upangishaji'],
 ['Search hosting tools…', 'Rechercher des outils…', 'Tafuta zana…'], ['Websites and aliases', 'Sites et alias', 'Tovuti na majina mbadala'],
 ['Active mailboxes', 'Boîtes actives', 'Masanduku hai'], ['Account files', 'Fichiers du compte', 'Faili za akaunti'],
 ['Linux hosting edition', 'Édition hébergement Linux', 'Toleo la upangishaji la Linux'], ['Evaluation build', 'Version d’évaluation', 'Toleo la majaribio'],
].forEach(row => add(...row));

// Dashboard groups
[['Hosting Management', 'Gestion de l’hébergement', 'Usimamizi wa upangishaji'], ['Email', 'E-mail', 'Barua pepe'], ['Files', 'Fichiers', 'Faili'],
 ['Databases', 'Bases de données', 'Hifadhidata'], ['Metrics', 'Statistiques', 'Vipimo'], ['Security', 'Sécurité', 'Usalama'], ['Software', 'Logiciels', 'Programu'],
 ['Advanced', 'Avancé', 'Ya hali ya juu'], ['Billing & Support', 'Facturation et assistance', 'Malipo na msaada'],
 ['Server Administration', 'Administration du serveur', 'Usimamizi wa seva'],
].forEach(row => add(...row));

// Tool names
[['API Tokens', 'Jetons d’API', 'Tokeni za API'], ['Address Importer', 'Importation d’adresses', 'Kiingiza anwani'], ['App Installer', 'Installateur d’applications', 'Kisakinishi programu'],
 ['Application Manager', 'Gestionnaire d’applications', 'Kidhibiti programu'], ['Audit Log', 'Journal d’audit', 'Kumbukumbu za ukaguzi'], ['Autoresponders', 'Répondeurs automatiques', 'Majibu ya kiotomatiki'],
 ['Backup Wizard', 'Assistant de sauvegarde', 'Mchawi wa nakala rudufu'], ['Bandwidth', 'Bande passante', 'Kipimo data'], ['Billing', 'Facturation', 'Malipo'],
 ['Challenge-Response Filter', 'Filtre de vérification des expéditeurs', 'Kichujio cha changamoto na jibu'], ['Change Language', 'Changer de langue', 'Badilisha lugha'],
 ['Configure Greylisting', 'Configurer la liste grise', 'Sanidi orodha ya kijivu'], ['Cron Jobs', 'Tâches planifiées', 'Kazi zilizoratibiwa'], ['Database Wizard', 'Assistant base de données', 'Mchawi wa hifadhidata'],
 ['Default Address', 'Adresse par défaut', 'Anwani chaguo-msingi'], ['Directory Privacy', 'Confidentialité des dossiers', 'Faragha ya folda'], ['Disk Usage', 'Utilisation du disque', 'Matumizi ya diski'],
 ['Dynamic DNS', 'DNS dynamique', 'DNS inayobadilika'], ['Email Accounts', 'Comptes de messagerie', 'Akaunti za barua pepe'], ['Email Deliverability', 'Délivrabilité des e-mails', 'Ufikishaji wa barua pepe'],
 ['Email Disk Usage', 'Espace des boîtes aux lettres', 'Matumizi ya diski ya barua'], ['Email Filters', 'Filtres de messagerie', 'Vichujio vya barua pepe'], ['Email Routing', 'Acheminement des e-mails', 'Uelekezaji wa barua pepe'],
 ['Encryption', 'Chiffrement', 'Usimbaji fiche'], ['Error Pages', 'Pages d’erreur', 'Kurasa za hitilafu'], ['Errors', 'Erreurs', 'Hitilafu'], ['FTP Accounts', 'Comptes FTP', 'Akaunti za FTP'],
 ['Feature Availability', 'Fonctionnalités disponibles', 'Upatikanaji wa vipengele'], ['Forwarders', 'Redirections d’e-mails', 'Vipelekaji'], ['Git Deployment', 'Déploiement Git', 'Usambazaji wa Git'],
 ['Git Version Control', 'Contrôle de version Git', 'Udhibiti wa matoleo wa Git'], ['Global Email Filters', 'Filtres globaux', 'Vichujio vya jumla'], ['Hosting Packages', 'Forfaits d’hébergement', 'Vifurushi vya upangishaji'],
 ['Hotlink Protection', 'Protection contre le hotlinking', 'Ulinzi dhidi ya viungo vya moja kwa moja'], ['IP Blocker', 'Blocage d’adresses IP', 'Kizuia IP'], ['Images', 'Images', 'Picha'], ['Indexes', 'Index de dossiers', 'Faharasa'],
 ['Leech Protection', 'Protection contre le partage d’accès', 'Ulinzi dhidi ya kushiriki nenosiri'], ['MIME Types', 'Types MIME', 'Aina za MIME'], ['Mailing Lists', 'Listes de diffusion', 'Orodha za barua'],
 ['Malware Scanner', 'Analyse antimalware', 'Kichanganuzi cha programu hasidi'], ['ModSecurity', 'ModSecurity', 'ModSecurity'], ['Off-site Backups', 'Sauvegardes externes', 'Nakala za nje'],
 ['Operation History', 'Historique des opérations', 'Historia ya shughuli'], ['Optimize Website', 'Optimiser le site', 'Boresha tovuti'], ['PHP PEAR Packages', 'Paquets PHP PEAR', 'Vifurushi vya PHP PEAR'],
 ['PHP Settings', 'Paramètres PHP', 'Mipangilio ya PHP'], ['PHP Version Manager', 'Versions de PHP', 'Kidhibiti matoleo ya PHP'], ['Perl Modules', 'Modules Perl', 'Moduli za Perl'],
 ['Raw Access Logs', 'Journaux d’accès bruts', 'Kumbukumbu ghafi za ufikiaji'], ['Redirects', 'Redirections', 'Uelekezaji upya'], ['Remote Database Access', 'Accès distant aux bases', 'Ufikiaji wa mbali wa hifadhidata'],
 ['Resellers', 'Revendeurs', 'Wauzaji'], ['Resource Usage', 'Utilisation des ressources', 'Matumizi ya rasilimali'], ['SFTP Access', 'Accès SFTP', 'Ufikiaji wa SFTP'], ['SSH Access', 'Accès SSH', 'Ufikiaji wa SSH'],
 ['SSL/TLS', 'SSL/TLS', 'SSL/TLS'], ['SSL/TLS Status', 'État SSL/TLS', 'Hali ya SSL/TLS'], ['Server Information', 'Informations serveur', 'Taarifa za seva'], ['Setup Node.js App', 'Application Node.js', 'Sanidi programu ya Node.js'],
 ['Setup Python App', 'Application Python', 'Sanidi programu ya Python'], ['Site Publisher', 'Publication rapide', 'Mchapishaji wa tovuti'], ['Spam Filters', 'Filtres antispam', 'Vichujio vya barua taka'],
 ['Support & About', 'Assistance et à propos', 'Msaada na kuhusu'], ['Track DNS', 'Suivi DNS', 'Fuatilia DNS'], ['Track Delivery', 'Suivi de livraison', 'Fuatilia uwasilishaji'], ['Trash', 'Corbeille', 'Tupio'],
 ['Two-Factor Authentication', 'Authentification à deux facteurs', 'Uthibitishaji wa hatua mbili'], ['Visitor Statistics', 'Statistiques de visite', 'Takwimu za wageni'], ['Visitors', 'Visiteurs', 'Wageni'],
 ['Web Disk', 'Disque web', 'Diski ya wavuti'], ['Website Backups', 'Sauvegardes du site', 'Nakala za tovuti'], ['Website Builder', 'Créateur de sites', 'Kijenzi cha tovuti'],
 ['WordPress Management', 'Gestion WordPress', 'Usimamizi wa WordPress'], ['Zone Editor', 'Éditeur de zone', 'Kihariri cha eneo'], ['Zone Editor (server)', 'Éditeur de zone (serveur)', 'Kihariri cha eneo (seva)'],
 ['phpMyAdmin', 'phpMyAdmin', 'phpMyAdmin'],
].forEach(row => add(...row));

// Tool descriptions
[['Allow chosen hosts to connect to your databases', 'Autorisez des hôtes choisis à se connecter à vos bases', 'Ruhusu wapangishi uliowachagua kuunganisha kwenye hifadhidata zako'],
 ['Alma Tech Labs Inc. contact and product information', 'Coordonnées et informations produit d’Alma Tech Labs Inc.', 'Mawasiliano na taarifa za bidhaa za Alma Tech Labs Inc.'],
 ['Back up and restore website files', 'Sauvegardez et restaurez les fichiers du site', 'Hifadhi nakala na urejeshe faili za tovuti'],
 ['Block website visitors by IP address or network', 'Bloquez des visiteurs par adresse IP ou réseau', 'Zuia wageni wa tovuti kwa anwani ya IP au mtandao'],
 ['Browse recent visitors to each website', 'Consultez les visiteurs récents de chaque site', 'Tazama wageni wa hivi karibuni wa kila tovuti'],
 ['Browse tables and run SQL in the browser', 'Parcourez les tables et exécutez du SQL dans le navigateur', 'Vinjari majedwali na uendeshe SQL kwenye kivinjari'],
 ['Browse, upload and edit website files', 'Parcourez, envoyez et modifiez les fichiers du site', 'Vinjari, pakia na uhariri faili za tovuti'],
 ['CPU, memory and process usage over time', 'Processeur, mémoire et processus dans le temps', 'Matumizi ya CPU, kumbukumbu na michakato kwa muda'],
 ['Catch mail sent to unknown addresses', 'Recevez le courrier envoyé à des adresses inconnues', 'Pokea barua zilizotumwa kwa anwani zisizojulikana'],
 ['Charts of visits, pages and referrers', 'Graphiques des visites, pages et référents', 'Chati za ziara, kurasa na wanaoelekeza'],
 ['Check MX, SPF, DKIM and DMARC records', 'Vérifiez les enregistrements MX, SPF, DKIM et DMARC', 'Kagua rekodi za MX, SPF, DKIM na DMARC'],
 ['Check certificate expiry for each website', 'Vérifiez l’expiration des certificats de chaque site', 'Kagua muda wa kuisha kwa vyeti vya kila tovuti'],
 ['Choose a PHP version for each website', 'Choisissez une version de PHP pour chaque site', 'Chagua toleo la PHP kwa kila tovuti'],
 ['Choose folders that show a file listing', 'Choisissez les dossiers qui affichent la liste des fichiers', 'Chagua folda zinazoonyesha orodha ya faili'],
 ['Choose local or remote mail delivery for a domain', 'Choisissez la livraison locale ou distante pour un domaine', 'Chagua uwasilishaji wa barua wa ndani au wa mbali kwa kikoa'],
 ['Compress text content so pages load faster', 'Compressez le texte pour accélérer les pages', 'Bana maandishi ili kurasa zipakie haraka'],
 ['Connect, review and deploy private repositories', 'Connectez, consultez et déployez des dépôts privés', 'Unganisha, kagua na usambaze hazina za faragha'],
 ['Contact details, password and two-factor sign-in', 'Coordonnées, mot de passe et connexion à deux facteurs', 'Maelezo ya mawasiliano, nenosiri na kuingia kwa hatua mbili'],
 ['Create FTP logins limited to a folder', 'Créez des accès FTP limités à un dossier', 'Unda akaunti za FTP zilizowekewa folda moja'],
 ['Create a database, user and privileges step by step', 'Créez une base, un utilisateur et des droits pas à pas', 'Unda hifadhidata, mtumiaji na haki hatua kwa hatua'],
 ['Create mailboxes, passwords and quotas', 'Créez des boîtes, mots de passe et quotas', 'Unda masanduku ya barua, manenosiri na viwango'],
 ['Create many addresses or forwarders from a file', 'Créez de nombreuses adresses ou redirections depuis un fichier', 'Unda anwani au vipelekaji vingi kutoka kwenye faili'],
 ['Create resellers with account limits', 'Créez des revendeurs avec des limites de comptes', 'Unda wauzaji wenye vikomo vya akaunti'],
 ['Create, suspend and retry hosting accounts', 'Créez, suspendez et relancez des comptes', 'Unda, simamisha na jaribu tena akaunti za upangishaji'],
 ['Databases, users and privileges for MariaDB and PostgreSQL', 'Bases, utilisateurs et droits pour MariaDB et PostgreSQL', 'Hifadhidata, watumiaji na haki za MariaDB na PostgreSQL'],
 ['Delay first-time senders to reduce spam', 'Retardez les nouveaux expéditeurs pour réduire le spam', 'Chelewesha watumaji wapya ili kupunguza barua taka'],
 ['Design pages with a drag-and-drop editor', 'Concevez des pages par glisser-déposer', 'Buni kurasa kwa kuburuta na kudondosha'],
 ['Download website access logs', 'Téléchargez les journaux d’accès', 'Pakua kumbukumbu za ufikiaji wa tovuti'],
 ['Edit DNS records for your domains', 'Modifiez les enregistrements DNS de vos domaines', 'Hariri rekodi za DNS za vikoa vyako'],
 ['Enforce domain-count allocations', 'Appliquez les limites de domaines', 'Simamia mgao wa idadi ya vikoa'],
 ['Filter mail for every address in the account', 'Filtrez le courrier de toutes les adresses du compte', 'Chuja barua za anwani zote katika akaunti'],
 ['Follow messages through the mail server', 'Suivez les messages dans le serveur de messagerie', 'Fuatilia ujumbe kupitia seva ya barua'],
 ['Forward addresses to other mailboxes', 'Redirigez des adresses vers d’autres boîtes', 'Peleka anwani kwenye masanduku mengine'],
 ['Hold mail from unknown senders for review', 'Retenez le courrier d’expéditeurs inconnus pour vérification', 'Zuia barua za watumaji wasiojulikana ili zikaguliwe'],
 ['Implemented features and remaining work', 'Fonctionnalités disponibles et travaux restants', 'Vipengele vilivyopo na kazi iliyobaki'],
 ['Install PHP extension packages for your account', 'Installez des paquets PHP pour votre compte', 'Sakinisha vifurushi vya PHP kwa akaunti yako'],
 ['Install Perl modules for your account', 'Installez des modules Perl pour votre compte', 'Sakinisha moduli za Perl kwa akaunti yako'],
 ['Install WordPress on an HTTPS website', 'Installez WordPress sur un site HTTPS', 'Sakinisha WordPress kwenye tovuti ya HTTPS'],
 ['Install WordPress, Easy Web and ClassicPress', 'Installez WordPress, Easy Web et ClassicPress', 'Sakinisha WordPress, Easy Web na ClassicPress'],
 ['Invoices, payments and plan changes', 'Factures, paiements et changements de formule', 'Ankara, malipo na mabadiliko ya mpango'],
 ['Issue or install website certificates', 'Émettez ou installez des certificats', 'Toa au sakinisha vyeti vya tovuti'],
 ['Keep a hostname pointed at a changing IP address', 'Gardez un nom d’hôte pointé vers une IP changeante', 'Weka jina la mpangishi likielekeza kwenye IP inayobadilika'],
 ['Live Linux resource and service status', 'État en direct des ressources et services', 'Hali ya moja kwa moja ya rasilimali na huduma'],
 ['Lock shared passwords for protected folders', 'Verrouillez les mots de passe partagés des dossiers protégés', 'Funga manenosiri yanayoshirikiwa ya folda zilizolindwa'],
 ['Look up public DNS records', 'Consultez les enregistrements DNS publics', 'Tafuta rekodi za DNS za umma'],
 ['Manage authoritative DNS records', 'Gérez les enregistrements DNS faisant autorité', 'Simamia rekodi rasmi za DNS'],
 ['Manage keys for encrypted mail', 'Gérez les clés du courrier chiffré', 'Simamia funguo za barua zilizosimbwa'],
 ['Manage keys for file transfer', 'Gérez les clés de transfert de fichiers', 'Simamia funguo za kuhamisha faili'],
 ['Manage keys for secure shell access', 'Gérez les clés d’accès SSH', 'Simamia funguo za ufikiaji wa SSH'],
 ['Manage read-only access to hosting data', 'Gérez l’accès en lecture aux données', 'Simamia ufikiaji wa kusoma tu wa data'],
 ['Manage resource settings and errors for your PHP-FPM pool', 'Gérez les ressources et erreurs de votre pool PHP-FPM', 'Simamia mipangilio na hitilafu za PHP-FPM yako'],
 ['Manage websites, aliases and document roots', 'Gérez les sites, alias et racines', 'Simamia tovuti, majina mbadala na folda kuu'],
 ['Measure actual account storage', 'Mesurez l’espace réellement utilisé', 'Pima hifadhi halisi ya akaunti'],
 ['Move server-classified spam out of the inbox', 'Déplacez le spam détecté hors de la boîte de réception', 'Ondoa barua taka kwenye kikasha'],
 ['Open your files as a network drive', 'Ouvrez vos fichiers comme un lecteur réseau', 'Fungua faili zako kama diski ya mtandao'],
 ['Password-protect website folders', 'Protégez des dossiers par mot de passe', 'Linda folda za tovuti kwa nenosiri'],
 ['Publish a simple starter page quickly', 'Publiez rapidement une page simple', 'Chapisha ukurasa rahisi wa kuanzia haraka'],
 ['Read recent website error messages', 'Lisez les erreurs récentes du site', 'Soma ujumbe wa hitilafu wa hivi karibuni'],
 ['Recover files and folders', 'Récupérez fichiers et dossiers', 'Rejesha faili na folda'],
 ['Require an authenticator code to sign in', 'Exigez un code d’authentification à la connexion', 'Hitaji msimbo wa uthibitishaji ili kuingia'],
 ['Resize and convert pictures from the file list', 'Redimensionnez et convertissez des images', 'Badilisha ukubwa na aina ya picha'],
 ['Review administrative activity', 'Consultez l’activité administrative', 'Kagua shughuli za usimamizi'],
 ['Review completed or failed jobs', 'Consultez les tâches terminées ou échouées', 'Kagua kazi zilizokamilika au zilizoshindwa'],
 ['Review recent requests and account processes', 'Consultez les requêtes et processus récents', 'Kagua maombi na michakato ya hivi karibuni'],
 ['Run a Node.js application behind your domain', 'Exécutez une application Node.js sur votre domaine', 'Endesha programu ya Node.js kwenye kikoa chako'],
 ['Run a Python application behind your domain', 'Exécutez une application Python sur votre domaine', 'Endesha programu ya Python kwenye kikoa chako'],
 ['Run discussion and announcement lists', 'Gérez des listes de discussion et d’annonces', 'Endesha orodha za majadiliano na matangazo'],
 ['Run encrypted backups and check progress', 'Lancez des sauvegardes chiffrées et suivez-les', 'Endesha nakala zilizosimbwa na ufuatilie'],
 ['Scan website files for known malware', 'Analysez les fichiers à la recherche de malware', 'Changanua faili za tovuti kutafuta programu hasidi'],
 ['Schedule account PHP scripts', 'Planifiez des scripts PHP', 'Ratibu hati za PHP za akaunti'],
 ['See data transferred by each website', 'Voyez les données transférées par chaque site', 'Ona data iliyohamishwa na kila tovuti'],
 ['See storage used by each mailbox', 'Voyez l’espace de chaque boîte aux lettres', 'Ona hifadhi inayotumiwa na kila sanduku la barua'],
 ['Send a domain to another address', 'Redirigez un domaine vers une autre adresse', 'Elekeza kikoa kwenye anwani nyingine'],
 ['Send automatic replies while away', 'Envoyez des réponses automatiques en votre absence', 'Tuma majibu ya kiotomatiki ukiwa mbali'],
 ['Show your own pages for HTTP errors', 'Affichez vos propres pages d’erreur HTTP', 'Onyesha kurasa zako za hitilafu za HTTP'],
 ['Sort or discard mail for one address', 'Triez ou supprimez le courrier d’une adresse', 'Panga au tupa barua za anwani moja'],
 ['Stage a public repository in a new site folder', 'Copiez un dépôt public dans un nouveau dossier', 'Weka hazina ya umma kwenye folda mpya'],
 ['Start, stop and monitor your applications', 'Démarrez, arrêtez et surveillez vos applications', 'Anzisha, simamisha na fuatilia programu zako'],
 ['Step-by-step backup and restore', 'Sauvegarde et restauration pas à pas', 'Nakala rudufu na urejeshaji hatua kwa hatua'],
 ['Stop other websites embedding your media', 'Empêchez d’autres sites d’intégrer vos médias', 'Zuia tovuti nyingine kutumia midia yako'],
 ['Tell browsers how to handle file extensions', 'Indiquez aux navigateurs comment traiter les extensions', 'Waambie vivinjari jinsi ya kushughulikia viendelezi'],
 ['Track queued and completed operations', 'Suivez les opérations en attente et terminées', 'Fuatilia shughuli zinazosubiri na zilizokamilika'],
 ['Use the panel in another language', 'Utilisez le panneau dans une autre langue', 'Tumia paneli kwa lugha nyingine'],
 ['Web application firewall rules for your websites', 'Pare-feu applicatif pour vos sites', 'Ngome ya programu za wavuti kwa tovuti zako'],
 ['Invoices, payments and plan prices', 'Factures, paiements et prix des formules', 'Ankara, malipo na bei za mipango'],
].forEach(row => add(...row));

let currentLanguage = 'en';
try { currentLanguage = localStorage.getItem('alma-language') || 'en'; } catch { /* per-browser fallback only */ }
if (!LANGUAGES[currentLanguage]) currentLanguage = 'en';

const t = text => (currentLanguage !== 'en' && T[currentLanguage][text]) || text;
const SKIP = 'code, pre, textarea, script, style, .bp-page, .editor, [data-no-translate], [contenteditable]';

function translateNode(root) {
    if (currentLanguage === 'en' || !root) return;
    const dictionary = T[currentLanguage];
    const elements = root.nodeType === 1 ? [root, ...root.querySelectorAll('*')] : [];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (node.parentElement?.closest(SKIP)) continue;
        const text = node.nodeValue.trim();
        const translated = text && dictionary[text];
        if (translated) node.nodeValue = node.nodeValue.replace(text, translated);
    }
    for (const element of elements) {
        if (element.closest(SKIP)) continue;
        for (const name of ['placeholder', 'title', 'aria-label']) {
            const value = element.getAttribute(name);
            if (value && dictionary[value]) element.setAttribute(name, dictionary[value]);
        }
    }
}

let translationQueued = false;
const pendingRoots = new Set();
const observer = new MutationObserver(records => {
    if (currentLanguage === 'en') return;
    records.forEach(record => record.addedNodes.forEach(node => pendingRoots.add(node.nodeType === 3 ? node.parentElement : node)));
    if (translationQueued) return;
    translationQueued = true;
    queueMicrotask(() => {
        translationQueued = false;
        const roots = [...pendingRoots];
        pendingRoots.clear();
        roots.forEach(translateNode);
    });
});

function applyLanguage(language) {
    currentLanguage = LANGUAGES[language] ? language : 'en';
    try { localStorage.setItem('alma-language', currentLanguage); } catch { /* per-browser fallback only */ }
    document.documentElement.lang = currentLanguage;
    observer.disconnect();
    if (currentLanguage !== 'en') {
        observer.observe(document.body, {childList: true, subtree: true});
        translateNode(document.body);
    }
}

document.addEventListener('DOMContentLoaded', () => applyLanguage(currentLanguage));

async function changeLanguageView() {
    view('Change Language', 'Use the panel in another language.', `<section class="panel"><form id="language-form">
        <label>Display language<select name="language">${Object.entries(LANGUAGES).map(([code, label]) => `<option value="${code}"${code === currentLanguage ? ' selected' : ''}>${esc(label)}</option>`).join('')}</select></label>
        <button type="submit">Save</button></form>
        <p class="note">Translations cover navigation, the dashboard and common controls. Text that has no translation yet appears in English. Your choice is saved to your login and this browser.</p></section>`);
    form('#language-form', async fields => {
        await api('/language', {language: fields.language});
        // Translations replace English text in place, so start from a fresh page.
        try { localStorage.setItem('alma-language', fields.language); } catch { /* reload still applies the saved login setting */ }
        location.reload();
    });
}
