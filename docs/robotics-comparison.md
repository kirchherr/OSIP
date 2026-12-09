# Robotik-Pilot: Posen interner Roboter mit zwei Werkzeugen beurteilen

**Fragestellung:** Erkennt OSIP Widersprüche zwischen den Posen desselben
stationären Markers besser als unser bisheriges Werkzeug? Wie lange braucht
ein Mensch mit jedem Werkzeug für eine korrekte Diagnose? Das sind zwei
getrennte Ergebnisse. Der Vergleich misst weder Motorreaktionen noch
Pipeline-Latenz und trifft keine Aussage über sichere Bewegung.

## Übergabe vor dem Lauf

**Datenquelle:** Für den Pilot kommen nur Roboter der eigenen Organisation oder
deren Simulationen infrage. Die Pilotleitung wählt eine bereits aufgezeichnete
Sequenz aus und hält intern fest, ob sie vom Roboter oder aus der Simulation
stammt. Ein externes Review ist davon unabhängig: Bewertet wird nur der dafür
freigegebene Ausschnitt; Zugriff auf Roboter oder Roboternetz ist nicht nötig.
Die öffentlichen Beispieldaten bleiben synthetisch.

Solange die internen Roboter noch nicht da sind, liefert der
[Zwei-Kamera-Prüfstand](robotics-simulation.md) neue reproduzierbare Aufnahmen
mit separaten Referenzlabels. Dafür bei `freeze` einsteigen; menschliche
Diagnosezeiten weiterhin in beiden Armen erheben.

| Rolle | Aufgabe |
| --- | --- |
| Pilotleitung | Eine deidentifizierte Aufnahme auswählen. Versionen, Konfigurationen, Rechner, Zeitschranke und Erfolgskriterien protokollieren. |
| Referenzperson | Unabhängig von beiden Werkzeugausgaben die erwartete Konfliktmeldung je Percept-ID bestimmen, z. B. aus bekannter simulierter Abweichung. Unentscheidbare Fälle vorab ausschließen und den Grund notieren. |
| Reviewer | Nur Aufnahme, Aufgaben und das jeweils zu prüfende Werkzeug erhalten. Keine Referenzlabels, andere Werkzeugausgabe oder ausgefüllten fremden Arbeitsblätter einsehen. |

Ein Fall ist **eine Ausgabe zum Zeitpunkt eines Percepts**, kein vollständiger
Vorfall. Wiederholte Warnungen in aufeinanderfolgenden Frames zählen je Frame.
Für die erste Runde kurze Ausschnitte mit normalen, widersprüchlichen und
verspäteten Beobachtungen wählen. Der Kontext vor dem Frame darf beiden
Reviewer-Gruppen zur Verfügung stehen, spätere Frames nicht. Nicht einen Arm
mit der gesamten Aufnahme und den anderen ohne Vorgeschichte beurteilen.

Beide Werkzeuge erhalten dieselben Beobachtungen in derselben Reihenfolge;
keine Schwellenwerte anhand der Testaufnahme einstellen. Benötigt das bisherige
Werkzeug ein natives Format, Original, Umwandlungsversion und Zuordnung seiner
Frame-IDs zu den OSIP-Percept-IDs aufbewahren. Die Software kann diese
inhaltliche Gleichheit nicht stellvertretend für das Team prüfen.

## 1. Aufnahme und Referenz fixieren

Voraussetzung ist Docker Compose; ein laufendes Gateway ist **nicht** nötig.
Die Pilotleitung legt die Aufnahme als `capture.jsonl` in einen neuen, privaten
Ordner **außerhalb des Repositorys**. [Format und Grenzen](robotics-pilot.md#review-a-team-capture)
bleiben gleich; Percept-IDs müssen eindeutig sein. Nur dieser Ordner wird
eingehängt. Netzwerkzugang ist zum Bauen, nicht zur Auswertung nötig.

```powershell
$env:OSIP_STUDY_DIR = (Resolve-Path 'C:\Pilot\Versuch-01').Path
docker compose -f compose.robotics-study.yaml run --build --rm study prepare /study
```

In einer POSIX-Shell stattdessen `export OSIP_STUDY_DIR=/absoluter/pfad`;
unter Linux zusätzlich `export STUDY_UID=$(id -u) STUDY_GID=$(id -g)` für den
Schreibzugriff des Containers setzen. Die Compose-Befehle sind identisch.

In `labels.json` jedes `null` durch `conflict`, `no_conflict` oder `exclude`
ersetzen. Keine Negativlabels aus einer fehlenden Werkzeugmeldung ableiten.
Im folgenden Beispiel die Baseline-Version ersetzen; bei beiden Werkzeugen
auch nicht standardmäßige Konfigurationen mit Kennung festhalten.

```powershell
docker compose -f compose.robotics-study.yaml run --rm study freeze /study --osip-version (git rev-parse HEAD) --baseline-version 'WERKZEUG-VERSION-KONFIG' --timeout-s 60
```

Die ausgegebene SHA-256 als Studienkennung **vor der Sichtung** außerhalb des
Arbeitsordners protokollieren (z. B. datiertes Laborbuch). Sie bindet Versionen,
Zeitlimit, Aufnahme und Referenzdatei; sie ist keine Signatur oder unabhängige
Zeitbestätigung. Die Befehle überschreiben keine vorhandenen Ergebnisse.
Für einen geänderten Versuch einen neuen Ordner verwenden.

## 2. Beide Arme durchführen

```powershell
$seal = 'STUDIENKENNUNG'
docker compose -f compose.robotics-study.yaml run --rm study replay /study --seal $seal
```

Der Replay ruft die unveränderten Physical-AI-Gateway-Handler pro Versuch in
einer frischen In-Prozess-Instanz auf. `osip-responses.jsonl` enthält genau
eine Antwort je Percept in Eingabereihenfolge. Das Vergleichswerkzeug startet
keine Fremdsoftware. Das Team spielt dieselbe Aufnahme mit seinem üblichen
Werkzeug ab und archiviert dessen Originalausgabe. Vorab festlegen, welche
Baseline-Meldung dem Konfliktereignis entspricht. In `baseline.json: alerts`
je ID `true` für gemeldet oder `false` für nicht gemeldet eintragen. Gab es
einen Importfehler, **nicht** `false` eintragen. Ohne vollständigen Lauf gibt
es keinen Vergleich. OSIP-Meldungen liest der Auswerter direkt aus dem Replay.

**Stoppuhrregel für beide Arme:** Start, sobald der vorbereitete Fall mit
Werkzeugausgabe sichtbar ist. Stopp bei der ersten verbindlich protokollierten
Entscheidung „Konflikt“ oder „kein Konflikt“. Bei Ablauf der gleichen Frist:
`timeout` und die volle Frist eintragen. Installation, Konvertierung,
Einmalaufwand und Zeit bis zur ersten Ausgabe separat notieren; diese Zeiten
werden nicht als menschliche Diagnosezeit verrechnet.

In `osip.json` bzw. `baseline.json` je Frame die drei Felder ausfüllen:

```json
{"reviewer":"R2","verdict":"no_conflict","elapsed_s":12.4}
```

Auch ausgeschlossene Frames bleiben auf beiden Arbeitsblättern, damit die
Reviewer nicht an der Aufgabenliste die Referenzauswahl erkennen. Nach
Möglichkeit zwei Reviewer einsetzen: Person A sieht einen Ausschnitt mit OSIP,
Person B denselben mit der Baseline; für den nächsten Ausschnitt die Zuordnung
wechseln. Keine Person soll denselben Fall zweimal diagnostizieren. Reihenfolge
und Abweichungen protokollieren. Bei nur einer Person ist der zweite Durchgang
durch Erinnerung verzerrt; Zeiten dann explorativ kennzeichnen. Methodischer
Hintergrund: [NIST, Blockbildung in Versuchsplänen](https://www.itl.nist.gov/div898/handbook/pri/section3/pri332.htm).

## 3. Auswerten und entscheiden

```powershell
docker compose -f compose.robotics-study.yaml run --rm study score /study --seal $seal
```

`report.json` enthält die Werte und Hashes der Eingaben, Werkzeugkennungen,
Einzelergebnisse und die Vergleichszahlen. Keine Aufnahme wird hochgeladen.

| Kennzahl | Auslegung |
| --- | --- |
| Fehlalarm (FP), Fehlalarmrate | Meldung bei negativem Referenzlabel; FP / (FP + TN). Nicht mit dem Anteil falscher Warnungen an allen Warnungen verwechseln. |
| Übersehener Konflikt (FN), Verpassrate | Keine Konfliktmeldung bei positivem Referenzlabel; FN / (FN + TP). |
| Diagnoseergebnis | Korrekte und falsche menschliche Urteile sowie Timeouts je Arm; getrennt von den automatischen Warnungen. |
| Gepaarte Zeitdifferenz | Je beidseits richtig beurteilter ID: Sekunden Baseline minus Sekunden OSIP. Positiver Median = OSIP in diesen Paaren schneller; negativ = Baseline schneller. |
| Reichweite | Anzahl eingeschlossener, ausgeschlossener und beidseits korrekt beurteilter Frames. Ohne Nenner oder korrektes Paar steht `null`, nicht null Prozent. |

Zur [Konfusionsmatrix](https://scikit-learn.org/stable/modules/model_evaluation.html#confusion-matrix):
`conflict` ist die positive Klasse. Ein leeres OSIP-Ereignis ist keine
Konfliktmeldung, **kein Nachweis für eine gültige Pose**. Verlorene/fehlerhafte
Ergebniszeilen werden nicht als negative Vorhersage imputiert.

Ein schnellerer Median unter wenigen korrekten Paaren kann mit mehr
Fehlmeldungen oder Timeouts einhergehen. Immer alle Zahlen mit Nennern
berichten. Benachbarte Frames sind nicht unabhängig. Für eine Folgeentscheidung
vorab mit dem Team akzeptable Fehlalarme, übersehene Konflikte und Zeitaufwand
vereinbaren; bei zu wenigen Fällen weitere unabhängige Aufnahmen einplanen.
Kein automatisches Urteil über Kauf, Sicherheit oder statistische Überlegenheit.

## Probelauf ohne Kundendaten

Der Ordner [comparison](../examples/robotics/comparison) enthält eine
synthetische Aufnahme und **erfundene** Referenz-, Baseline- und Zeitdaten.
In einem leeren Studienordner nur `capture.jsonl` kopieren. Wie oben
`prepare` ausführen und die erzeugte Labelvorlage mit `rehearsal/labels.json`
ersetzen. Beim `freeze` exakt `--osip-version rehearsal-only --baseline-version
synthetic-baseline --timeout-s 60` verwenden. Den ausgegebenen Hash an `replay`
übergeben. Die beiden Arbeitsblätter bytegetreu durch die gleichnamigen Dateien
aus `rehearsal/` ersetzen und `score` ausführen. In diesem Beispiel müssen
3/4 Frames in die Wertung eingehen, für die simulierte Baseline 1 FP und 1 FN
erscheinen und genau ein korrektes Paar mit 7 Sekunden Differenz verbleiben.
Das prüft die Rechnung; es ist **kein** Nachweis eines Kundennutzens.
