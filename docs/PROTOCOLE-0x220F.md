# Goodix GXFP3200, puce 0x220F : notes techniques

Ce qui a été observé sur le capteur d'un Unowhy Y13 de 2020 (Y13G010S4EI, BIOS du 06/06/2020)
depuis Linux, en complément
du [PROTOCOL.md](https://github.com/enBeg-Code/goodix-milan-driver/blob/main/docs/PROTOCOL.md)
d'enBeg-Code (puce 0x2202), dont le protocole de base est repris.

## Matériel

| | |
|---|---|
| Nœud ACPI | `\_SB_.PCI0.SPI1.FP03`, HID et CID `GXFP3200` |
| MODALIAS | `acpi:GXFP3200:GXFP3200:` (la règle udev doit finir par `*`) |
| Bus | contrôleur SPI Intel LPSS (`pxa2xx-spi`, PCI `00:19.0`), nœud `/dev/spidev1.0` une fois lié |
| GPIO | contrôleurs `INT3453` (Gemini Lake) ; la broche de reset n'est pas utilisée |
| Identifiant de puce | `0x00220fa6` (registre `0x0000`, octets `0f a6 00 22`) |
| Type de capteur | 12 dans le pilote Windows : 80 × 64 pixels, 12 bits |

Le DSDT déclare aussi d'autres capteurs absents de ce PC (`FTE3600`, `ELAN8D02`, `FS4304` sur le
même bus SPI1, tous avec `_STA = 0`). Seul `GXFP3200` est présent (`_STA = 0x0F`).

## Transactions

Identiques à la 0x2202 : `F0 aH aL` (adresse), `F1` + lecture, `F0 aH aL 00 01 vH vL` (écriture
d'un registre 16 bits), commandes d'un octet (`C0` repos, `C2` capture).

## Initialisation (une fois, à l'ouverture)

```
write 0x0124 = 0x0D00
write 0x0204 = 0x0000
C0 ; attendre 15 ms
registres "mode 2" de la 0x2208 :
  00BA=8001 00CA=0000
  0084=C6C8 0086=C6CE 0088=C7BF 008A=CFC3 008C=C8C8 008E=C9C9 0090=BFBF 0092=C2C2
  0094=C000 0096=C200 0098=0000 009A=0000
  00D2=0000 00D4=0000 00D6=0000 00D8=0000
  0050=0501 00D0=0000 0070=0000 0072=0000 0074=0000
  0026=1200 0012=0403 0020=4010
```

Sans cette initialisation (séquence de la 0x2202 seule), le bit « image prête » (`0x08` dans
`0x0126`) ne monte jamais.

Valeurs relevées avant toute écriture : `0x0080..0x009E` =
`4900 2880 2828 2828 2828 2828 2828 2828 2828 2828 2800 2800 2800 2800 0000 0000`.

## Capture (avant chaque image)

```
C0 ; 2 ms
lire 0x0126 -> st ; si st : écrire 0x0124 = st
écrire 0x0124 = 0x00FF
registres "mode 5" de la 0x2208 :
  005C=0080 012A=0008 0052=0008 0054=0100 0066=0200 007C=4401 0228=0000
  0070=0000 0072=0000 0074=0000
C2 ; 2 ms
écrire 0x0054 = 0x0110
attendre le bit 0x08 de 0x0126 (quelques dizaines de ms)
écrire 0x0124 = statut
adresse 0xAAAA, puis lire 8164 octets avec F1 (en morceaux de 4092 octets)
lire 0x0074, 0x0072 (graine de brouillage, toujours 0 ici)
C0
```

## Format de l'image

8164 octets = 80 lignes × 102 octets + 4 octets de CRC.

- Le CRC est un CRC-32/MPEG-2 sur les 8160 premiers octets, rangé comme sur la 0x2202 :
  `crc >> 8, crc, crc >> 24, crc >> 16`. Il a permis de trouver la longueur de l'image sans la
  connaître : on lit plus d'octets que nécessaire et on cherche la position où le CRC correspond.
- Chaque ligne : 96 octets de pixels (16 groupes de 6 octets → 4 pixels de 12 bits, même
  décodage que la 0x2202), puis 6 octets à zéro.
- Image retenue : 64 pixels de large × 80 lignes, dans l'ordre des données.

## Canal saturé

Les lignes `r % 4 == 3` restent autour de 4088 (sur 4095) et ne réagissent presque pas au doigt
(écart ~12 contre ~680 pour les autres lignes). Les trois autres canaux ont des niveaux de fond
différents (~2380, ~2000, ~2820), corrigés par la soustraction du fond.

Essais sans effet : `0x0098` et `0x009A` de `0x0000` à `0xD000` ne changent aucun canal. Le
registre qui règle ce canal reste à trouver (pistes : `0x0084..0x0092`, ou un registre écrit
seulement à l'initialisation). Le pilote reconstruit ces lignes par la moyenne de leurs voisines.

## Mesures

| | capteur vide | doigt posé |
|---|---|---|
| écart moyen au fond (fond − image) | 2,5 à 29 | 640 à 665 |
| énergie des crêtes (`gm_ridge_energy`) | 36,7 à 37,4 | 46,5 à 55,8 |

Seuils retenus : doigt absent sous 41, présent au-dessus de 44, qualité minimale 300.

Appariement (`gm-match.c`, images préparées de 60 × 76) : 94 à 231 entre images d'un même appui,
3 à 7 entre deux doigts différents ; seuil d'acceptation 12.
