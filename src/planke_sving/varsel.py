"""Windows-varsler. Filnavn og feiltekster sendes som miljøvariabler og blir aldri en del av skriptet."""

import base64
import logging
import os
import subprocess
import sys

log = logging.getLogger("planke-sving")

APP_ID = "planke-sving"

# Teksten settes med InnerText, så tegn som & og < i et filnavn er bare tekst.
_SKRIPT = r"""
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml('<toast duration="long"><visual><binding template="ToastGeneric"><text/><text/></binding></visual></toast>')
$t = $x.GetElementsByTagName('text')
$t.Item(0).InnerText = $env:PS_TITTEL
$t.Item(1).InnerText = $env:PS_TEKST
if ($env:PS_AAPNE) {
  $x.DocumentElement.SetAttribute('activationType', 'protocol')
  $x.DocumentElement.SetAttribute('launch', ([Uri]$env:PS_AAPNE).AbsoluteUri)
}
$n = [Windows.UI.Notifications.ToastNotification]::new($x)
if (-not $env:PS_BARE_TEST) {
  [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:PS_APP).Show($n)
}
Write-Output $x.GetXml()
"""


def vis(tittel: str, tekst: str, aapne: str = "", bare_test: bool = False) -> str:
    """Viser et varsel. Klikk åpner `aapne` (en fil eller mappe). Et varsel som feiler, stopper aldri arbeidet."""
    log.info("Varsel: %s: %s", tittel, tekst)
    if sys.platform != "win32":
        return ""
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand",
             base64.b64encode(_SKRIPT.encode("utf-16-le")).decode()],
            env={**os.environ, "PS_TITTEL": tittel, "PS_TEKST": tekst[:300], "PS_AAPNE": str(aapne),
                 "PS_APP": APP_ID, "PS_BARE_TEST": "1" if bare_test else ""},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if r.returncode != 0:
            log.warning("Varselet kunne ikke vises: %s", r.stderr.decode("cp850", "replace")[-300:])
        return r.stdout.decode("cp850", "replace")
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("Varselet kunne ikke vises: %s", e)
        return ""


def spor(tittel: str, tekst: str) -> bool:
    """Ja/nei-spørsmål i et eget vindu. Nei er forhåndsvalgt."""
    if sys.platform != "win32":
        return False
    import ctypes
    JA_NEI, SPORSMAL, NEI_FORST, FORAN = 0x4, 0x20, 0x100, 0x10000 | 0x40000
    return ctypes.windll.user32.MessageBoxW(None, tekst, tittel, JA_NEI | SPORSMAL | NEI_FORST | FORAN) == 6
