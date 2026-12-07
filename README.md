# BashGraph – erster Prototyp

BashGraph startet eine Bash im **bestehenden Terminal** und öffnet daneben ein Fenster mit dem beobachteten Shell-Verlauf. Die Eingaben bleiben im Terminal; das Fenster zeigt die aktuelle Shell blau, den übrigen aktiven Pfad grün und bereits verlassene Knoten grau. Ein Mausklick ändert die aktuelle Shell nicht. Ein Hostwechsel wird markiert. Der Verlauf existiert nur für die laufende Sitzung.

![BashGraph-Fenster mit drei ineinander verschachtelten Bash-Shells; die dritte Shell ist aktiv](docs/bashgraph-stufe-3.png)

Beispielansicht mit drei Shell-Knoten; Benutzername, Rechnername und Prozessnummern sind beispielhaft.

## Voraussetzungen

- Linux, Bash, Python 3.10 oder neuer und das Python-Modul `tkinter` (auf Debian/Ubuntu gegebenenfalls das Paket `python3-tk`).
- Ein interaktives Terminal und eine verfügbare grafische Desktop-Sitzung (X11 oder Wayland).
- Für entfernte Rechner: SSH und dort ebenfalls Bash. Python und ein Grafik-Desktop sind auf den entfernten Rechnern **nicht** nötig.

## Start

Im Projektordner in einem normalen Terminal ausführen:

```bash
python3 bashgraph.py
```

Alternativ kann das Shell-Skript `./start-bashgraph.sh` aufgerufen werden. Es startet dasselbe Python-Programm und funktioniert auch, wenn es mit seinem Pfad aus einem anderen Verzeichnis aufgerufen wird. Für die Dauer der Sitzung legt es, falls nicht bereits vorhanden, `~/.bashgraph.sh` an und ergänzt einen markierten Block in `~/.bashrc`. Dadurch werden auch lokale Untershells erkannt. Beim normalen Beenden der Sitzung oder Schließen des Fensters entfernt es den Block und die selbst angelegte Datei wieder. Ein symbolischer Link `~/.bashrc` bleibt erhalten; geändert wird dessen Ziel. Andere Ergänzungen an der `.bashrc` bleiben nach Möglichkeit erhalten.

Eine bestehende `~/.bashgraph.sh` wird nie überschrieben oder gelöscht. Ist ihr Inhalt anders als die Projektversion oder ist sie ein symbolischer Link, bricht der Starter mit einem Hinweis ab. Die lokale Einrichtung ist jeweils nur für eine Sitzung gleichzeitig möglich; dazu verwendet sie `~/.bashgraph-local.lock`. Bei `SIGKILL`, Stromausfall oder anderem unerwarteten Abbruch kann die Bereinigung ausbleiben. In diesem Fall müssen der markierte temporäre Block in `.bashrc`, die gegebenenfalls angelegte `.bashgraph.sh` und das Lock-Verzeichnis nach Prüfung manuell entfernt werden. Werden die temporären Einträge während der Sitzung verändert oder die `.bashrc` ersetzt, verzichtet der Starter auf unsichere Änderungen und gibt einen Hinweis aus. Gleichzeitige externe Änderungen während der Bereinigung sind nicht vollständig abgesichert.

Die erste Bash wird automatisch integriert. `exit` beendet sie und schließt das Fenster. Auch das Schließen des Fensters beendet die BashGraph-Sitzung; laufende Programme und SSH-Verbindungen können dabei abgebrochen werden.

## Weitere lokale Bash-Shells

Beim Start über `./start-bashgraph.sh` erfolgt die Einbindung für die Dauer der Sitzung automatisch. Beim direkten Aufruf von `python3 bashgraph.py` kann die Integration stattdessen einmalig in der eigenen `~/.bashrc` eingebunden werden. Den Pfad entsprechend dem tatsächlichen Projektordner anpassen:

```bash
source /home/robreder/Data/Projects/BashGraph/bashgraph.sh
```

Die Zeile muss direkt in der `.bashrc` stehen, nicht nur in einer bedingt ausgeführten Funktion. Nach der Änderung BashGraph neu starten. Die Integration ist mehrfaches Einbinden innerhalb derselben Bash gewohnt. Sie ist nur in interaktiven Bash-Shells mit Terminalausgabe aktiv. BashGraph ändert die `.bashrc` nicht selbst.

Beispiel im BashGraph-Terminal: `bash`, nochmals `bash`, anschließend zweimal `exit`. Das Fenster sollte jeweils die aktuelle Shell und danach den Rückweg anzeigen.

## SSH und weitere Rechner

Für einfache interaktive Aufrufe wie `ssh benutzer@rechner` überträgt BashGraph vor dem Login die Integration in ein privates temporäres Verzeichnis `/tmp/bashgraph.*` auf dem Ziel. Dort startet es eine interaktive Bash mit einer temporären Startdatei, die auch die vorhandene `~/.bashrc` lädt. Bestehende `~/.bashrc` und `~/.bashgraph.sh` werden dabei **nicht geändert**. Beim normalen Beenden der SSH-Shell mit `exit` oder Strg+D wird das temporäre Verzeichnis auf dem Ziel gelöscht, bevor die Verbindung endet. Das Verlassen einer mit `bash` gestarteten Untershell löscht es nicht. Jede SSH-Sitzung besitzt ihr eigenes Verzeichnis; auch lokale Konfigurationsdateien bleiben unverändert.

Die Einrichtung verwendet eine **zusätzliche SSH-Verbindung** mit denselben Host-Key-Prüfungen wie üblich; dadurch können zweimal Passwort- oder andere Authentifizierungsabfragen erscheinen. Sie benötigt `bash`, `mktemp`, `cat`, `rm` und ein beschreibbares `/tmp` auf dem Ziel. Scheitert die Vorbereitung, erscheint ein Hinweis und der eigentliche SSH-Aufruf wird normal ausgeführt. Der zweite Aufruf startet ausdrücklich Bash mit PTY statt der normalen Login-Shell: Login-Startdateien wie `~/.bash_profile`, eine andere konfigurierte Shell und SSH-Einstellungen für eigene Remote-Befehle können sich daher anders verhalten. Ein Aufruf von `bash` ohne Argumente lädt auch in Untershells die temporäre Integration; andere Bash-Aufrufe bleiben unverändert.

Bei einem Verbindungsabbruch oder gewaltsamen Beenden kann das Aufräumen ausbleiben, besonders wenn die zweite SSH-Verbindung nicht zustande kommt. Dann kann das zugehörige temporäre Verzeichnis auf dem Ziel verbleiben und muss gegebenenfalls dort manuell entfernt werden. Frühere Versionen haben `~/.bashgraph.sh` und eine Zeile in `~/.bashrc` dauerhaft eingerichtet; diese bereits vorhandenen Dateien und Zeilen werden nicht automatisch gelöscht. Sie können bei Bedarf nach Prüfung manuell entfernt werden.

Unterstützt werden einfache Aufrufe mit `-4`, `-6`, `-C`, `-A`, `-a`, `-t`, `-tt` sowie `-p`, `-i`, `-l`, `-J`, `-F` jeweils mit separatem Argument. Andere Optionen, SSH-Aufrufe mit einem entfernten Befehl, `command ssh`, vorhandene `ssh`-Funktionen/Aliase und SSH aus anderen Programmen laufen unverändert **ohne automatische Einrichtung**. SSH-Konfigurationen wie `RemoteCommand` oder erzwungene Serverbefehle können die Einrichtung ebenfalls verhindern. `ProxyJump`-Zwischenstationen werden nicht eingerichtet.

Für einen weiteren SSH-Sprung wird die Integration aus dem temporären Verzeichnis des ersten Ziels verwendet; `AcceptEnv` ist hierfür nicht nötig. Andere SSH-Aufrufe ohne den BashGraph-Wrapper können stattdessen manuell eingerichtet werden, siehe unten.

Alternativ kann die Datei `bashgraph.sh` manuell auf **jeden** beteiligten Rechner kopiert werden, beispielsweise nach `~/.bashgraph.sh`, und dort in `~/.bashrc` eingebunden werden:

```bash
source ~/.bashgraph.sh
```

Danach von BashGraph aus normal `ssh benutzer@rechner` ausführen. Voraussetzung ist, dass die entfernte interaktive Bash diese `.bashrc` tatsächlich lädt. Manche Login-Konfigurationen laden nur `~/.bash_profile` oder `~/.profile`; dort muss dann die `.bashrc` eingebunden oder die Integration ausdrücklich geladen werden. Die genaue Einrichtung hängt von der jeweiligen Serverkonfiguration ab. Für weitere SSH-Sprünge gilt dasselbe auf jedem Zielrechner. Es sind keine `SendEnv`-/`AcceptEnv`-Einstellungen und keine Weitergabe von Umgebungsvariablen erforderlich: Die Meldungen laufen über die Terminalverbindung zurück.

Ohne Integration auf einem Ziel bleibt dessen Shell unsichtbar. Für einen einmaligen Versuch kann man dort die kopierte Datei interaktiv mit `source ~/.bashgraph.sh` laden; der Knoten erscheint beim nächsten Prompt. Die Integration sendet auch außerhalb von BashGraph spezielle OSC-Terminalsequenzen: Gängige Terminalemulatoren ignorieren unbekannte OSC-Sequenzen normalerweise, das Verhalten hängt aber vom Terminal ab. Soll sie nur bei Bedarf aktiv sein, kann man sie stattdessen manuell in jeder darzustellenden Shell laden.

## Protokoll

Vor jedem Prompt sendet die Integration die Bytefolge `ESC ] 777 ; BashGraph ; ID ; HOST ; USER ; PID BEL`. Die ID besteht aus Hostname, Bash-PID und zwei Zufallszahlen; sie bleibt für die Lebensdauer dieser Shell gleich. Die Felder enthalten ASCII-Buchstaben, Ziffern und `._@:-`; die PID ist dezimal. Der lokale Proxy entfernt nur syntaktisch gültige Meldungen bis einschließlich 1024 Bytes und leitet andere Terminaldaten unverändert weiter. Unvollständige Präfixe werden bis zur nächsten Eingabe beziehungsweise zum Sitzungsende gepuffert. Eine ID ist nicht kryptografisch sicher oder garantiert weltweit eindeutig.

## Grenzen des Prototyps

- Es handelt sich um eine **aus Prompt-Meldungen abgeleitete** Darstellung, nicht um eine vollständige oder verifizierte Prozesshierarchie. Jeder neu beobachtete Prompt wird unter dem zuletzt aktiven Knoten eingeordnet. Nicht integrierte Zwischenstationen bleiben unsichtbar.
- SSH selbst ist kein eigener Knoten; ein Hostwechsel wird nur erkannt, wenn sich der gemeldete Hostname ändert. Eine SSH-Verbindung zum gleichen Host und verschiedene Rechner mit gleichem Hostnamen sind nicht erkennbar.
- Der Status aktualisiert sich beim nächsten Prompt, nicht sofort beim Start oder Ende eines Prozesses. Shells ohne Prompt, andere Shell-Typen und nicht interaktive SSH-Befehle werden nicht erfasst. Nach Abbruch ist der Rückweg erst sichtbar, wenn eine integrierte Shell wieder ihren Prompt ausgibt.
- Terminal-Multiplexer, verschachtelte Terminalprogramme und manche Remote-Konfigurationen können die Steuersequenzen filtern oder verändern. Im Prototyp nicht unterstützt sind Shells mit `--norc` und komplexe Job-Control-/Multiplexer-Szenarien.
- Jeder Prozess mit Zugriff auf die Terminalausgabe kann Meldungen fälschen. Die Anzeige ist **kein Sicherheitsnachweis**. Die Integration beeinflusst `PROMPT_COMMAND`; andere Shell-Erweiterungen, die diesen später überschreiben oder unerwartet verändern, können sie deaktivieren.
- Der Proxy leitet die Terminaldaten weiter, ist aber noch kein vollwertiger Terminalemulator. GUI und Sitzung sind gekoppelt; Sitzungswiederherstellung, persistente Historie und mehrere Tabs fehlen.

## Tests

```bash
python3 -m unittest -v
```

Die Tests prüfen den Parser, die Verlaufskorrektur, die SSH-Einrichtung mit einem simulierten SSH-Programm und verschachtelte Bash-Shells über ein Pseudoterminal. Der grafische Test wird ohne Desktop übersprungen; ein SSH-Server ist nicht erforderlich.

## Lizenz und Autor

MIT-Lizenz, siehe `LICENSE`. Copyright © 2026 Robert Reder, Niederneukirchen, Österreich · `r.reder@gmx.at`.

Bei der Entwicklung wurde KI-Unterstützung eingesetzt.
