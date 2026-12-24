# Plan: Apps und Spiele als Pakete

Stand 23.12.2026. Noch nichts davon ist umgesetzt.

## Ziel

- Jede App lässt sich einzeln installieren, aktualisieren und entfernen.
- Was installiert ist, übersteht einen Neustart.
- Jede App hat eine eigene Version. Ein neues Spiel ändert keine
  gemeinsame Datei mehr.
- Eine kaputte App stört die anderen nicht.

## Entscheide

| Frage | Vorschlag | Warum |
|---|---|---|
| Ein Repo oder viele? | Vorerst eines, ein Ordner je App | Die Schnittstelle ändert sich noch mit jedem Spiel. Ein fertiger Ordner lässt sich später samt Historie auslagern |
| Python einfrieren? | Nein, `.py` kopieren | Eine Änderung braucht so kein neues MicroPython |
| Grafiktreiber teilen? | Einmal bauen, in jedes Paket kopieren | Gut 14 MB je Spiel, bei 56 GB frei. Kein Spiel hängt an der Treiberversion eines anderen |
| Vulkan-Schicht teilen? | Nein, vorerst nicht | `drive/src/gpu.c` (216 Zeilen) und `pyramid/src/render.c` (550) arbeiten verschieden. Erst beim dritten 3D-Spiel neu beurteilen |
| Grosse Spieldaten | GitHub-Releases | Pyramide 370 MB, High Road 79 MB: zu gross für Git |

## Das Paket

```
/data/apps/pyramid/
    app.json      Beschreibung
    __init__.py   leer
    main.py       der Python-Teil
    sound.py      eigene Musik und Effekte (falls vorhanden)
    card.raw      Bild fürs Menü
    bin/          Programm, Bibliotheken, Treiber (nur 3D-Spiele)
    data/         Spielwelt
    LICENSES      Quellen und Lizenzen
    files.md5     Prüfsummen, vom Werkzeug geschrieben
```

```json
{"name": "pyramid", "title": "LOST PYRAMID", "tag": "3D labyrinth",
 "kind": "game", "version": "1.1.0", "api": 1, "color": "FFB43C"}
```

- `kind`: `game` erscheint in der Arcade, `app` im Launcher.
- `api`: die Schnittstelle, für die das Paket gebaut ist. Passt sie nicht zum
  System, sagt die Karte das, statt abzustürzen.
- `name` ist auch der Name des Python-Pakets. Er darf nicht wie ein Modul des
  Systems heissen (`camera`, `music` ...); das Werkzeug lehnt das ab.
- Spielstände gehören nicht ins Paket, sondern nach `/data/var/`. Entfernen
  und neu installieren behält sie.

## Der Ordner im Repository

```
system/      Shell, Hardware, Dienste (heute app/ ohne Spiele)
sdk/         gamekit, vfx, Klangsynthese, Bau des Grafiktreibers, Vorlagen
apps/        pyramid/  highroad/  prism/  nebula/  ...
kernel/  micropython/  modem/  payload/  tools/      wie heute
```

## Schritte

Jeder Schritt ist für sich brauchbar; danach kann man aufhören.

### 0. Aufräumen: offene Spiele nach `main`

| Branch | Zustand | Konflikte mit dem Pyramiden-Branch |
|---|---|---|
| `t3/pyramid-labyrinth-game` (enthält Breakout-Spin und High Road) | gepusht | keine mit `main` |
| `t3/breakout-levels-sounds-extras` | nicht committet | 13 in `game_prism.py`, 3 in `music.py`, je 1 in `soundtrack.py` und README |
| `t3/fruit-tree-scroll-game` | nicht committet | 4 in `arcade.py`, 6 in `music.py`, je 1 in `soundtrack.py` und README |

In dieser Reihenfolge. Die 13 in `game_prism.py` brauchen Sorgfalt: beide
Branches haben Ball und Schläger umgebaut.

**Fertig, wenn** alle Spiele aus `main` im Simulator starten und Prism Break
auf dem iPhone gespielt ist.

### 1. Pakete auf dem iPhone

- `packages.py` (neu): sucht `/data/apps/*/app.json`, prüft `api`, lädt und
  entlädt Pakete. `appkit.installed()` und die Arcade fragen dort nach.
- Shell: `/data` ist beim Start noch nicht da. Sobald es kommt, sucht sie neu
  (`on_storage` liest heute nur das Layout neu).
- Arcade: Spiele kommen aus den Paketen statt aus `GAMES`. Ein Spiel wird erst
  geladen, wenn man es braucht; ein kaputtes bekommt eine Fehlerkarte. Heute
  reisst ein Fehler in einem Spiel die ganze Arcade mit. Das Menü lässt sich
  scrollen; heute werden die Karten mit jedem Spiel kleiner.
- `tools/app.sh`:

  ```sh
  tools/app.sh build pyramid      # Paket nach build/apps/pyramid
  tools/app.sh install pyramid    # aufs iPhone, geprüft, dann umgeschaltet
  tools/app.sh list               # hier und auf dem iPhone, mit Versionen
  tools/app.sh remove pyramid
  ```

  Es überträgt nur Dateien, deren Prüfsumme anders ist (die 370 MB also nur,
  wenn sie sich ändern), legt sie daneben ab und benennt erst am Schluss um.
- Lost Pyramid zieht als erstes um. `/data/pyramid` wird verschoben, nicht neu
  übertragen; der Rekord bleibt.
- Der Simulator bekommt den Ordner `apps/` ebenfalls.

**Fertig, wenn** Lost Pyramid nach einem Neustart noch da ist, `deploy.sh` es
nicht anrührt, und ein absichtlich kaputtes Paket nur seine eigene Karte
verliert.

### 2. Klang ins Paket

- `music.py` behält die Synthese und die allgemeinen Effekte. Stücke, Effekte
  und Zusammenstellungen der Spiele wandern in deren `sound.py`.
- Der Player bekommt mit dem Stück auch das Paket genannt und lädt dessen
  `sound.py`. Effektnummern gelten dann je Paket; heute teilen sich alle Spiele
  eine Liste in `soundtrack.py`.

**Fertig, wenn** die Stücke Sample für Sample gleich klingen wie vorher (per
Prüfsumme) und ein neues Spiel `music.py`, `soundtrack.py` und `arcade.py`
nicht mehr anfasst.

### 3. Repository umbauen

- Mit `git mv` in die Ordner oben, in einem eigenen Commit ohne andere
  Änderungen, damit die Historie lesbar bleibt.
- `drive/mesa.sh` und `pyramid/driver.sh` bauen denselben Mesa-Stand: zu einem
  Skript in `sdk/` zusammenlegen. Ebenso `push.sh` der beiden Spiele durch
  `tools/app.sh` ersetzen.
- Übrige Spiele als Pakete. Vorlage `sdk/template/` für neue.

**Fertig, wenn** alle Spiele als Paket installiert sind und keines mehr im
Systemabbild steckt.

### 4. Versionen und Releases

- Tags je App: `pyramid-v1.1.0`, `highroad-v1.0.0`, `system-v1.0.0`.
- `tools/app.sh release pyramid` packt das Paket und legt es als
  GitHub-Release ab; `install pyramid@1.1.0` holt es von dort. Wer nur spielen
  will, muss dann keine Spielwelt berechnen (Blender, podman).
- Das Repository ist öffentlich und hat noch keine eigene Lizenz: vorher
  festlegen. High Roads Auto (CC BY 4.0) verlangt die Nennung der Urheber, sie
  muss ins Paket.

**Fertig, wenn** sich ein Spiel aus einem frischen Checkout ohne Backen
installieren lässt.

### 5. Später, falls gewünscht

- Einzelne Apps in eigene Repositories (`git filter-repo` behält die
  Historie), sobald `api` eine Weile stabil war.
- Installieren direkt auf dem iPhone über WLAN, mit einer kleinen App dafür.

## Geprüft

Mit dem MicroPython des iPhones (1.29) im Container:

- ein Paket aus einem zweiten Ordner lädt, auch mit `@micropython.viper`;
- nach dem Austausch der Datei lädt es ohne Neustart der App neu;
- ein Syntaxfehler im Paket lässt sich abfangen.

Die Konfliktzahlen stammen aus einer Probe-Zusammenführung; an den Branches
wurde nichts geändert.

## Risiken

- **Schritt 0:** Prism Break kann sich nach dem Zusammenführen anders spielen.
  Das muss jemand von Hand prüfen.
- **Schritt 1:** `/data` erscheint erst nach dem Start. Bis dahin fehlen die
  Spiele im Menü.
- **Schritt 3:** Er verschiebt fast alle Dateien. Währenddessen sollte keine
  andere Session an Spielen arbeiten.
