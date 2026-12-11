#!/bin/bash
# Retire le pilote du capteur d'empreinte installé par install.sh.
# Les empreintes enregistrées restent dans /var/lib/fprint (à supprimer avec Fingwit ou
# fprintd-delete). fprintd et libpam-fprintd restent installés.
#
# Usage : sudo ./uninstall.sh
set -u
[ "$(id -u)" = 0 ] || { echo "Lance ce script avec sudo : sudo ./uninstall.sh"; exit 1; }

D=/sys/bus/spi/devices/spi-GXFP3200:00
rm -f /usr/lib/x86_64-linux-gnu/libfprint-2/tod-1/libfprint-2-tod-goodixmilan.so
rm -f /etc/udev/rules.d/60-goodixmilan-spidev.rules
udevadm control --reload
[ -e "$D/driver" ] && echo spi-GXFP3200:00 > "$D/driver/unbind"
[ -e "$D/driver_override" ] && echo > "$D/driver_override"
systemctl restart fprintd.service 2>/dev/null || true
echo "Pilote du capteur d'empreinte retiré."

O=/usr/share/glib-2.0/schemas/zz_fingwit-connexion.gschema.override
if [ -e "$O" ]; then
  echo
  echo "L'empreinte à l'écran de connexion est encore autorisée dans Fingwit. Pour la retirer :"
  echo "    sudo rm $O && sudo glib-compile-schemas /usr/share/glib-2.0/schemas/"
fi
