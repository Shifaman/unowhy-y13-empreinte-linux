#!/usr/bin/env python3
"""Diagnostic de capture pour le capteur Goodix GXFP3200 (variantes Milan, testé sur 0x220F).

Lancé par diagnostic-capteur.sh (en root) :  python3 -I diagnostic-capteur.py /dev/spidevX.Y DOSSIER

Essaie trois séquences de capture connues sur les puces soeurs (0x2202, 0x2208, config
"normale" du pilote Windows), garde la première qui donne une image au CRC valide, puis
enregistre des images brutes (capteur vide, avec doigt) et un résumé JSON. Ne touche qu'à
des registres de configuration volatils (effacés à l'extinction), jamais à la mémoire OTP.
"""
import ctypes
import fcntl
import json
import os
import struct
import sys
import time

DEV, OUT = sys.argv[1], sys.argv[2]
FIFO_CHUNK = 4092                  # tient dans le tampon spidev par défaut (4096)
READ_TOTAL = 6 * FIFO_CHUNK        # 24552 octets : plus que toute variante connue (max 17956)

# Séquences de capture des puces soeurs (registre, valeur)
MODE_A = [(0x005C, 0x0080), (0x0120, 0x0408), (0x0052, 0x0008), (0x0050, 0x0501)]  # 0x2202
INIT_B = [(0x00BA, 0x8001), (0x00CA, 0x0000),
          (0x0084, 0xC6C8), (0x0086, 0xC6CE), (0x0088, 0xC7BF), (0x008A, 0xCFC3),
          (0x008C, 0xC8C8), (0x008E, 0xC9C9), (0x0090, 0xBFBF), (0x0092, 0xC2C2),
          (0x0094, 0xC000), (0x0096, 0xC200), (0x0098, 0x0000), (0x009A, 0x0000),
          (0x00D2, 0x0000), (0x00D4, 0x0000), (0x00D6, 0x0000), (0x00D8, 0x0000),
          (0x0050, 0x0501), (0x00D0, 0x0000), (0x0070, 0x0000),
          (0x0072, 0x0000), (0x0074, 0x0000),
          (0x0026, 0x1200), (0x0012, 0x0403), (0x0020, 0x4010)]                    # 0x2208
MODE_B = [(0x005C, 0x0080), (0x012A, 0x0008), (0x0052, 0x0008), (0x0054, 0x0100),
          (0x0066, 0x0200), (0x007C, 0x4401), (0x0228, 0x0000),
          (0x0070, 0x0000), (0x0072, 0x0000), (0x0074, 0x0000)]                      # 0x2208
INIT_C = [(0x0204, 0x0000), (0x00BA, 0x8001), (0x00CA, 0x0000), (0x0084, 0xB3C0),
          (0x0086, 0xC4BB), (0x0088, 0xBABA), (0x008A, 0xB2B2), (0x008C, 0xAAAA),
          (0x008E, 0xC1C1), (0x0090, 0xBBBB), (0x0092, 0xB1B1), (0x0094, 0xA800),
          (0x0096, 0xB600), (0x0098, 0xBF00), (0x009A, 0xBA00), (0x0050, 0x0501),
          (0x00D0, 0x0000), (0x0070, 0x0000), (0x0072, 0x5678), (0x0074, 0x1234),
          (0x0026, 0x1200), (0x0020, 0x4010), (0x0012, 0x0403)]                    # config "normale"
MODE_C = [(0x005C, 0x0080), (0x012A, 0x0008), (0x0052, 0x0008), (0x0054, 0x0100)]

fd = os.open(DEV, os.O_RDWR)
fcntl.ioctl(fd, 0x40016B01, struct.pack('B', 0))   # SPI_IOC_WR_MODE = 0
fcntl.ioctl(fd, 0x40016B03, struct.pack('B', 8))   # SPI_IOC_WR_BITS_PER_WORD = 8


def message(parts):
    """Un message SPI (CS tenu bas du début à la fin). parts = [(octets_tx | None, n_rx)]."""
    keep, desc = [], b''
    for tx, rxlen in parts:
        if tx is not None:
            b = ctypes.create_string_buffer(tx, len(tx))
            desc += struct.pack('=QQIIHBBBBBB', ctypes.addressof(b), 0, len(tx), 0, 0, 8, 0, 0, 0, 0, 0)
        else:
            b = ctypes.create_string_buffer(rxlen)
            desc += struct.pack('=QQIIHBBBBBB', 0, ctypes.addressof(b), rxlen, 0, 0, 8, 0, 0, 0, 0, 0)
        keep.append(b)
    fcntl.ioctl(fd, 0x40006B00 | ((32 * len(parts)) << 16), desc)   # SPI_IOC_MESSAGE(n)
    return keep[-1].raw


def cmd(c):
    message([(bytes([c]), 0)])


def set_addr(a):
    message([(bytes([0xF0, a >> 8, a & 0xFF]), 0)])


def read(a, n):
    set_addr(a)
    return message([(b'\xF1', 0), (None, n)])


def read16(a):
    b = read(a, 2)
    return b[0] << 8 | b[1]


def write16(a, v):
    message([(bytes([0xF0, a >> 8, a & 0xFF, 0x00, 0x01, v >> 8, v & 0xFF]), 0)])


def read_fifo(total):
    set_addr(0xAAAA)
    out = b''
    while len(out) < total:
        out += message([(b'\xF1', 0), (None, min(FIFO_CHUNK, total - len(out)))])
    return out


TABLE = []
for i in range(256):
    c = i << 24
    for _ in range(8):
        c = ((c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if c & 0x80000000 else (c << 1) & 0xFFFFFFFF
    TABLE.append(c)


def crc_scan(raw):
    """Longueurs L telles que les 4 octets à L-4 sont le CRC-32/MPEG-2 de raw[:L-4]."""
    hits, c = [], 0xFFFFFFFF
    for i in range(len(raw) - 3):
        if i >= 64:
            w = raw[i:i + 4]
            if w == bytes([(c >> 8) & 0xFF, c & 0xFF, c >> 24, (c >> 16) & 0xFF]):
                hits.append([i + 4, 'goodix'])
            elif w == c.to_bytes(4, 'big'):
                hits.append([i + 4, 'big'])
            elif w == c.to_bytes(4, 'little'):
                hits.append([i + 4, 'little'])
        c = ((c << 8) & 0xFFFFFFFF) ^ TABLE[(c >> 24) ^ raw[i]]
    return hits


def capture(regs):
    """Une capture. Renvoie (brut, historique du statut IRQ, prête, graine)."""
    cmd(0xC0)
    time.sleep(0.002)
    st = read16(0x0126)
    if st:
        write16(0x0124, st)
    write16(0x0124, 0x00FF)
    for a, v in regs:
        write16(a, v)
    cmd(0xC2)
    time.sleep(0.002)
    write16(0x0054, 0x0110)
    t0, hist, ready = time.monotonic(), [], False
    while time.monotonic() - t0 < 1.0:
        st = read16(0x0126)
        if not hist or hist[-1] != st:
            hist.append(st)
        if st & 0x08:
            ready = True
            break
        time.sleep(0.002)
    if ready:
        write16(0x0124, st)
    raw = read_fifo(READ_TOTAL)
    seed = (read16(0x0074), read16(0x0072))
    cmd(0xC0)
    return raw, ['0x%04x' % s for s in hist], ready, ['0x%04x' % s for s in seed]


def hexdump(a, n):
    return read(a, n).hex(' ')


resume = {'puce': None, 'registres_avant': {}, 'essais': [], 'methode': None, 'captures': []}

b = read(0x0000, 4)
resume['puce'] = '0x%08x' % (b[2] << 24 | b[3] << 16 | b[0] << 8 | b[1])
print('Puce :', resume['puce'])
for a, n in ((0x0000, 64), (0x0050, 16), (0x0070, 8), (0x0080, 32), (0x0120, 16), (0x0200, 16)):
    resume['registres_avant']['0x%04x' % a] = hexdump(a, n)
resume['statut_irq_initial'] = '0x%04x' % read16(0x0126)

print('\nNe touche PAS le capteur pendant les essais...')
methodes = [('A', None, MODE_A), ('B', INIT_B, MODE_B), ('C', INIT_C, MODE_C)]
choisie = None
for nom, init, regs in methodes:
    if init:
        write16(0x0124, 0x0D00)
        write16(0x0204, 0x0000)
        cmd(0xC0)
        time.sleep(0.015)
        for a, v in init:
            write16(a, v)
    for essai in range(2):
        raw, hist, ready, seed = capture(regs)
        hits = crc_scan(raw)
        resume['essais'].append({'methode': nom, 'essai': essai + 1, 'image_prete': ready,
                                 'statuts': hist, 'graine': seed, 'crc_valides': hits[:10]})
        with open(os.path.join(OUT, 'essai_%s%d.bin' % (nom, essai + 1)), 'wb') as f:
            f.write(raw)
        print('  méthode %s, essai %d : image prête=%s, statuts=%s, CRC valides=%s'
              % (nom, essai + 1, ready, hist, hits[:3] or 'aucun'))
        if ready and hits:
            choisie = (nom, regs)
            break
    if choisie:
        break

resume['methode'] = choisie[0] if choisie else None


def serie(etiquette, n):
    for k in range(n):
        raw, hist, ready, seed = capture(choisie[1])
        hits = crc_scan(raw)
        nom = '%s_%d.bin' % (etiquette, k + 1)
        with open(os.path.join(OUT, nom), 'wb') as f:
            f.write(raw)
        resume['captures'].append({'fichier': nom, 'image_prete': ready, 'statuts': hist,
                                   'graine': seed, 'crc_valides': hits[:10]})
        print('  %s : image prête=%s, CRC valides=%s' % (nom, ready, hits[:3] or 'aucun'))
        time.sleep(0.1)


if choisie:
    print('\nLa méthode %s donne des images valides.' % choisie[0])
    print('Capteur vide :')
    serie('vide', 3)
    input('\n>>> Pose ton doigt bien à plat sur le capteur, garde-le posé, puis appuie sur Entrée.')
    print('Doigt posé :')
    serie('doigt', 3)
    input('\n>>> Retire ton doigt, puis appuie sur Entrée.')
    serie('vide_apres', 1)
    input('\n>>> Pose un AUTRE doigt (ou le même, décalé), garde-le posé, puis appuie sur Entrée.')
    serie('doigt2', 2)
    input('\n>>> Retire ton doigt, puis appuie sur Entrée.')
else:
    print('\nAucune méthode ne donne d\'image au CRC valide. Les données brutes sont quand même')
    print('enregistrées pour analyse.')

with open(os.path.join(OUT, 'resume.json'), 'w') as f:
    json.dump(resume, f, indent=2, ensure_ascii=False)
os.close(fd)
print('\nTest terminé.')
