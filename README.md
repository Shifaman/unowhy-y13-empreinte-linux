# Lecteur d'empreinte de l'Unowhy Y13 (modèle 2020) sous Linux

*[English summary below](#english-summary)*

Un pilote Linux pour le capteur d'empreinte **Goodix GXFP3200, puce 0x220F** (80 × 64 pixels)
de l'**Unowhy Y13 de 2020**. Ce capteur ne marchait que sous Windows. Avec ce pilote, il marche
avec la pile standard de Linux (`fprintd`) : enregistrement des doigts, déverrouillage de
l'écran, `sudo`, et connexion à la session.

> **Uniquement pour les Y13 de 2020** (par exemple la référence Y13G010S4EI).
> **Ça ne marche pas sur les modèles plus récents.**

> **Expérimental.** Testé sur un seul PC : Unowhy Y13 de 2020 (référence Y13G010S4EI, BIOS du
> 06/06/2020, Celeron N4100), Linux Mint 22.3 XFCE, noyau 7.0, libfprint 1.94.7+tod1. Les retours
> d'autres Y13 de 2020 sont les bienvenus (ouvre un ticket, mais sans jamais y joindre d'images
> d'empreinte).

## Est-ce que ton PC est compatible ?

Vérifie la référence et la date du BIOS de ton Y13 :

```bash
cat /sys/class/dmi/id/product_name /sys/class/dmi/id/bios_date
```

Il faut un Y13 de 2020 (BIOS daté de 2020, référence comme `Y13G010S4EI`). Vérifie ensuite
qu'il a bien le capteur :

```bash
ls /sys/bus/spi/devices/ | grep GXFP3200
```

Si `spi-GXFP3200:00` s'affiche, c'est la bonne famille de capteur. Il existe plusieurs puces
sous ce même nom : le script d'installation lit l'identifiant de la tienne et **n'installe
rien** si ce n'est pas une 0x220F. Sur un Y13 plus récent, il s'arrête donc sans rien changer.

## Installation (Linux Mint 22, Ubuntu 24.04 et dérivés)

```bash
sudo apt install git
git clone https://github.com/Shifaman/unowhy-y13-empreinte-linux.git
cd unowhy-y13-empreinte-linux
sudo ./install.sh
```

Le script installe de quoi compiler, compile le pilote, branche le capteur, vérifie la puce,
installe le pilote et redémarre `fprintd`. Il ne remplace pas le libfprint du système : le
pilote est un module « TOD » que le libfprint d'Ubuntu et de Mint charge tout seul.

Ensuite, enregistre ton doigt dans **Empreintes digitales** (l'application Fingwit, dans le menu
de Linux Mint), ou dans un terminal :

```bash
fprintd-enroll -f right-index-finger
fprintd-verify
```

L'enregistrement demande **16 appuis**. Pose le doigt bien à plat, retire-le complètement à
chaque fois, et décale-le un peu entre deux appuis (haut, bas, gauche, droite, bout du doigt) :
le capteur est petit, il faut couvrir toute la surface du doigt.

## Se connecter à sa session avec l'empreinte (Linux Mint)

1. Dans **Empreintes digitales** (Fingwit), active l'authentification par empreinte. Elle
   marche alors pour déverrouiller l'écran et pour `sudo`.
2. À l'écran de connexion (au démarrage), Fingwit demande quand même le mot de passe tant que
   son réglage caché `login-enabled` est à `false`. L'application n'a pas de bouton pour le
   changer, et il est lu par le système (pas par ton compte). Pour l'activer :

   ```bash
   printf '[org.x.fingwit]\nlogin-enabled=true\n' | sudo tee /usr/share/glib-2.0/schemas/zz_fingwit-connexion.gschema.override && sudo glib-compile-schemas /usr/share/glib-2.0/schemas/
   ```

   Pour revenir en arrière :

   ```bash
   sudo rm /usr/share/glib-2.0/schemas/zz_fingwit-connexion.gschema.override && sudo glib-compile-schemas /usr/share/glib-2.0/schemas/
   ```

Si tu te connectes par empreinte, le **trousseau de clés** (mots de passe enregistrés par
certaines applications) reste verrouillé : il demandera ton mot de passe la première fois
qu'une application en a besoin. Ton mot de passe reste toujours accepté à la place du doigt.

## Désinstaller

```bash
sudo ./uninstall.sh
```

Les empreintes enregistrées restent dans `/var/lib/fprint` jusqu'à ce que tu les supprimes
(Fingwit ou `fprintd-delete`).

## Comment ça marche

Le pilote est une adaptation de
[enBeg-Code/goodix-milan-driver](https://github.com/enBeg-Code/goodix-milan-driver), écrit pour
la puce 0x2202 (108 × 88) des ASUSPRO P5440FA. Le protocole SPI est le même (famille Goodix
« Milan ») ; ce qui change pour la 0x220F :

- **Démarrage** : la séquence d'initialisation et de capture de la puce 0x2208, reprise de la
  [PR n°1](https://github.com/enBeg-Code/goodix-milan-driver/pull/1) de ce dépôt. Sans elle, la
  0x220F ne signale jamais d'image prête.
- **Image** : 80 lignes de 102 octets (64 pixels de 12 bits + 6 octets vides) et un CRC, soit
  8 164 octets. L'image est gardée dans ce sens : 64 pixels de large, 80 lignes.
- **Canal saturé** : avec cette configuration, une ligne sur quatre reste saturée et ne voit
  pas le doigt. Le pilote la reconstruit à partir de ses deux voisines.
- **Réglages mesurés** sur le capteur : détection du doigt (énergie des crêtes ~37 capteur vide,
  46 à 56 avec un doigt), 16 images par empreinte au lieu de 12.

Mesures sur le PC de test : bruit du capteur vide 3,5 contre ~475 avec un doigt (écart moyen au
fond) ; score d'appariement 94 à 231 entre deux images du même appui, 3 à 7 entre deux doigts
différents, pour un seuil d'acceptation de 12.

Détails techniques : [docs/PROTOCOLE-0x220F.md](docs/PROTOCOLE-0x220F.md). Différences avec le
pilote d'origine : comparer `src/goodixmilan.c` avec celui d'enBeg-Code (commit `ccb858e`).

## Limites connues

- Le registre qui règle le canal saturé n'est pas connu (`0x98` et `0x9A` n'y font rien).
- Pas de calibration OTP ni de broche de reset : le capteur marche avec ses réglages par défaut.
- Aucune détection de faux doigt, et les taux d'erreur n'ont été mesurés que sur peu d'images.
  La connexion par empreinte est un confort, pas une sécurité forte.
- Il faut un libfprint avec la prise en charge « TOD » (Ubuntu, Linux Mint). Fedora et Arch
  demanderaient d'intégrer le pilote dans libfprint lui-même.

## Une autre puce ?

`sudo ./tools/diagnostic-capteur.sh` essaie trois séquences de capture connues sur les puces
voisines, trouve la taille de l'image grâce à son CRC et enregistre des images brutes dans
`tools/resultats-…/`. C'est ainsi que la 0x220F a été prise en charge. **Ces fichiers sont des
images de tes empreintes : ne les publie pas.**

## Crédits

- [enBeg-Code/goodix-milan-driver](https://github.com/enBeg-Code/goodix-milan-driver) : protocole,
  algorithme d'appariement, structure du pilote (LGPL-2.1-or-later).
- [filippobrundia](https://github.com/filippobrundia) : registres de la puce 0x2208 (PR n°1).
- L'adaptation à la puce 0x220F (tests, analyse des images, code) a été faite avec l'aide de
  **Claude** (Anthropic). Comme pour tout code, relis-le avant de lui faire confiance.

Ce projet n'est affilié ni à Unowhy ni à Goodix ; ces noms servent seulement à identifier le
matériel.

## Licence

[LGPL-2.1-or-later](LICENSE), comme libfprint et le pilote d'origine.

## English summary

Linux driver (libfprint TOD module) for the **Goodix GXFP3200 fingerprint sensor, chip ID
0x220Fxx** (80 × 64 px, Goodix "Milan" sensor type 12) found in the **2020 Unowhy Y13** laptop
(e.g. Y13G010S4EI). **It does not work on newer Y13 models.**
Adapted from [enBeg-Code/goodix-milan-driver](https://github.com/enBeg-Code/goodix-milan-driver)
(chip 0x2202) using the 0x2208 init/capture registers from its PR #1. Frame: 80 rows × 102 bytes
(64 px + 6 padding) + CRC-32/MPEG-2 = 8164 bytes; one readout channel in four saturates with this
configuration and is interpolated. Tested on one 2020 Y13 (Linux Mint 22.3, libfprint 1.94.7+tod1).
Install with `sudo ./install.sh` (it checks the chip ID and installs nothing on other chips).
See [docs/PROTOCOLE-0x220F.md](docs/PROTOCOLE-0x220F.md) for the protocol notes.
