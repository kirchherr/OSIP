# Robotik-Pilot ohne Hardware: Zwei Kameras, ein Marker

**Frage:** Erkennt OSIP einen Widerspruch zwischen zwei Messungen derselben
Markerpose? Ein beweglicher Kameraträger beobachtet einen stationären Marker.
OSIP erhält nur die rekonstruierten Posen, keine Weltkoordinaten der Referenz
und keine Fehlerlabels. Die Szene ist ein Prüfstand für interne Roboter, kein
digitaler Zwilling eines bereits vermessenen Roboters.

## Versuch starten

Im Repository-Stamm mit Docker Compose (Linux-Container, x86-64):

```powershell
docker compose -f compose.robotics-sim.yaml run --build --rm sim --seed 41 --cycles 25
```

Unter Linux zuerst `mkdir -p build/marker-lab` und
`export STUDY_UID="$(id -u)" STUDY_GID="$(id -g)"` ausführen. Nur der Build
benötigt Netz für fehlende Images und Wheels. Der Lauf hat kein Netz, keine
GPU, keine Roboterschnittstelle und schreibt nach `build/marker-lab/seed-41/`.
Vorhandene Versuche werden nicht überschrieben; für eine Wiederholung
`--output /output/wiederholung` verwenden. Gleicher Seed, gleiche Zyklenzahl
und gleiche numerische Umgebung sollen dieselbe Aufnahme liefern. Bei einem
CPU- oder Versionswechsel die Hashes neu vergleichen.

| Datei | Inhalt und Empfänger |
| --- | --- |
| `capture.jsonl` | Zwei Produzentendeskriptoren, dann OSIP-Pakete in Empfangsreihenfolge. Einzige Dateneingabe für beide Werkzeuge. |
| `labels.json` | Von der gesetzten Störung abgeleitetes Konfliktlabel pro zugestelltem Paket, mit Aufnahme-Hash. Nur für die Studienleitung. |
| `truth.json` | Simulatorpose, Lagefehler in Metern und Grad, Zeitpunkte und nicht zugestellte Frames. Nicht an Reviewer geben. |
| `simulation-responses.jsonl` | Ausgabe des unveränderten OSIP-Piloten, getrennt von der Referenz. |
| `simulation.json` | Seed, Versionen, Hashes von Szene, Generator, Lock und Artefakten, Ereignisabweichungen, Konfliktmatrix und Positionsfehler. |

Für den [gepaarten Werkzeugvergleich](robotics-comparison.md) nur
`capture.jsonl` und `labels.json` in einen frischen Studienordner übernehmen.
Direkt bei `freeze` beginnen, die echte Version des bisherigen Werkzeugs
festhalten und die versiegelte Aufnahme in beiden Armen verwenden. Diagnosezeit
mit verblindeten Reviewern messen. Simulationszeit, injizierte Verzögerung und
Laufzeit des Replays sind **keine** menschlichen Diagnosezeiten.

## Modell und Annahmen

Stand der Werkzeugauswahl: 8. Dezember 2026. [MuJoCo Core](https://pypi.org/project/mujoco-core/)
integriert einen frei ausschwingenden Feder-Dämpfer-Schlitten mit 2-ms-Schritten.
Zwei virtuelle Kameras im Abstand von 12 cm beobachten alle 80 ms vier
Eckpunkte eines geneigten, 20 cm breiten Quadrats.
[MuJoCo camprojection](https://mujoco.readthedocs.io/en/stable/XMLreference.html#sensor-camprojection)
liefert Bildkoordinaten. Nach Sichtfeld- und Tiefenprüfung und mit Pixelrauschen
schätzt [OpenCV IPPE_SQUARE](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html)
die Pose für jede Kamera separat. Ein Test prüft Orientierung und Translation
ohne Rauschen direkt gegen MuJoCo, an drei Trägerpositionen. Die schlanke
CPU-Simulation benötigt weder Renderer noch Middleware; sie ist nicht Teil
von OSIP Core oder des normalen Gateway-Images.

Pro Seed variieren Startauslenkung (3 bis 10 cm), Pixelrauschen
(Standardabweichung 0,08 bis 0,22 px), Kalibrierversatz (8 bis 12 cm) und
Reihenfolge der fünf Fälle. Dies sind gewählte Testbereiche, keine gemessenen
Eigenschaften interner Sensoren. Die Konfidenz der Produzenten ist unkalibriert.

| Fall | Eingriff | Erwartung an OSIP |
| --- | --- | --- |
| Nominal | Beide Kameras liefern mit unabhängigem Pixelrauschen. | Zwei Beobachtungen, kein Konflikt. |
| Einseitiger Versatz | Nur B liefert eine im Weltkoordinatensystem verschobene Pose. | Konflikt bei Ankunft von B; A allein ist noch kein Widerspruch. |
| Verspätung | B kommt nach 59 bis 62 ms statt 4 bis 7 ms, Gültigkeit 40 ms. | Das abgelaufene Paket erzeugt kein neues Pose-Ereignis. |
| Ausfall | B liefert kein Paket. | Nur A wird bewertet; der Ausfall zählt separat. |
| Gemeinsamer Versatz | Beide liefern gleichartig verschobene Posen. | Kein relativer Konflikt, obwohl beide absolut falsch liegen. |

## Referenzergebnis

Lokaler Lauf mit MuJoCo Core 4.1.0, OpenCV 4.14.0.94 und NumPy 2.5.5.
Pro Seed 25 Zyklen, 50 geplante und 45 zugestellte Einzelmessungen:

| Seed | Richtig gemeldete Konflikte | Fehlalarme / übersehene Konflikte | Mittlerer Positionsfehler bei gemeinsamem Versatz |
| ---: | ---: | ---: | ---: |
| 17 | 5 | 0 / 0 | 10,2 cm |
| 23 | 5 | 0 / 0 | 8,5 cm |
| 71 | 5 | 0 / 0 | 11,0 cm |

Jeweils 40 korrekt als konfliktfrei bewertete Pakete, fünf absichtlich
ausgefallene Pakete, keine unerwarteten Ereignisse und keine Aktionsvorschläge.
Dies ist ein Regressionstest mit bekannten Störungen, keine Schätzung einer
Fehlalarmrate im Betrieb und kein Nachweis eines Vorteils gegenüber dem
bisherigen Werkzeug. Jeder Lauf endet mit Status 0 bei erwarteten Ereignissen,
1 bei Abweichungen und 2 bei ungültigen Argumenten oder Ausgabeproblemen.
Die separaten Geometrie-, Reproduzierbarkeits-, Negativ- und Replaytests:

```bash
docker compose -f compose.robotics-sim.yaml run --build --rm --entrypoint python sim /opt/osip/marker_lab/verify.py
```

## Grenzversuch: 5 cm und 5 Grad

Der erste Versuch lag mit 8 bis 12 cm Versatz deutlich über der
Konfliktschwelle. Der ergänzende Versuch `marker-boundary/1` prüft die
Entscheidungsgrenze. Reproduktion aus dem Repository-Stamm, mit denselben
Linux-Dateirechten wie oben:

```bash
docker compose -f compose.robotics-sim.yaml run --build --rm --entrypoint python sim /opt/osip/marker_lab/boundary.py --output /output/mein-grenzversuch
```

Das Ziel muss neu sein. Die feste Matrix verwendet zwei neue Seeds (613, 947),
drei Marker-Neigungen (6°, 25°, 40°), fünf Fälle und acht Wiederholungen pro
Kombination. Die Fälle werden pro Seed gemischt. Beide Kameras liefern stets
rechtzeitig, mit 0,18 px unabhängigem Eckpunktrauschen. Der Fehler wird nur
auf die von B gemeldete Pose angewandt: Verschiebung entlang der Welt-x-Achse
oder Drehung um die lokale Marker-z-Achse. Beides sind definierte Störungen
der Posenausgabe, keine Messmodelle eines konkreten internen Sensors.

**Referenz:** Maßgeblich ist der *eingebrachte* relative Fehler, nicht der
Abstand der verrauschten Schätzwerte. Erst bei Ankunft von B wird bewertet;
A ist als `exclude` markiert. OSIP sieht weder Label noch Störungsparameter.
Die Regel des Piloten bleibt unverändert: Abstand > 5 cm **oder** Drehwinkel
> 5°. Ein nominal korrekt tolerierbares Paar kann durch Messrauschen
daher trotzdem einen Alarm auslösen.

| Eingebrachter Fehler | Bewertete Paare | Erwartete Konflikte | Gemeldete Konflikte |
| --- | ---: | ---: | ---: |
| Keiner | 48 | 0 | 0 |
| 49 mm | 48 | 0 | 0 |
| 51 mm | 48 | 48 | 48 |
| 4,9° | 48 | 0 | 18 |
| 5,1° | 48 | 48 | 42 |

Damit gab es bei den Winkelfällen 18 Fehlalarme und sechs übersehene
Konflikte. Im rauschfreien Kontrolltest entsprechen die rekonstruierten
Abstände und Winkel den Eingriffen bis auf 0,01 mm bzw. 0,001°. Das sind
Befunde für diese Szenen, keine Fehlerraten für reale Kameras. Ein
erfolgreicher Programmlauf bedeutet, dass der Versuch vollständig ausgewertet
wurde, nicht dass er ohne Fehlalarme blieb.

Die Studienleitung findet unter `build/marker-lab/mein-grenzversuch/` den
Bericht `report.json` und je Seed eine reguläre `capture.jsonl` mit separaten
`labels.json` für das bestehende Vergleichskit. `pairs.json` enthält Neigung,
Fall, gemessenen Paarabstand und Urteil pro Paar und bleibt bei der
Studienleitung. Den zweiten Werkzeugarm nicht durch synthetische Ergebnisse
ersetzen. Änderungen an der Entscheidungsregel auf anderen Entwicklungsfällen
prüfen; die veröffentlichten Seeds sind keine unangetastete Testmenge mehr.

## Weniger Fehlalarme bei 5 Grad?

`marker-refinement/1` vergleicht den bisherigen IPPE-Schätzer mit IPPE plus
[OpenCV-Levenberg-Marquardt-Verfeinerung](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html).
Die Verfeinerung minimiert den Reprojektionsfehler pro Kamera anhand derselben
vier Eckpunkte; sie bekommt weder Referenzpose noch Label und wartet nicht
auf weitere Frames. Schwellen (5 cm oder 5°), Zeitstempel, Fallreihenfolge,
Fehlerinjektion und OSIP-Replay bleiben gleich. Der Versuch bricht ab, wenn
die SHA-256-Prüfsummen der verrauschten Eingabepixel beider Varianten abweichen
oder die bewerteten Paare nicht zusammenpassen.

Vorab festgelegt: Bei 4,9° muss die Zahl der Fehlalarme sinken, bei 5,1° darf
die Zahl der übersehenen Konflikte nicht steigen. Zusätzlich wird geprüft,
ob **jeder einzelne zuvor erkannte** Konflikt weiterhin erkannt wird.
Das zweite Kriterium ist strenger als gleiche Gesamtsensitivität.

| Stichprobe | Fehlalarme bei 4,9°: bisher / verfeinert | Übersehen bei 5,1°: bisher / verfeinert | Neu übersehen / zurückgewonnen |
| --- | ---: | ---: | ---: |
| Entwicklung, 2 bekannte Seeds, je 48 Paare pro Winkelfall | 18 / 15 | 6 / 6 | 1 / 1 |
| Prüfung, 8 neue Seeds, je 192 Paare pro Winkelfall | 71 / 47 | 23 / 23 | 3 / 3 |

Die Fehlalarmrate auf den neuen 4,9°-Fällen sank von 37,0 % auf 24,5 %.
Bei 5,1° erkannten beide Varianten 169 von 192 Konflikten. Die drei
Kontrollfälle (kein Fehler, 49 mm, 51 mm; zusammen 576 Paare) blieben alle
korrekt. Damit ist das Zählkriterium in diesem Versuch erfüllt, das strengere
Einzelfallkriterium nicht. **Keine Umstellung des Standardpiloten.** Neue
Seeds prüfen hier neues Rauschen und eine neue Fallreihenfolge, nicht neue
Kameras oder eine neue Störungsverteilung. Gleiche Fehlzahlen belegen weder
statistische Nichtunterlegenheit noch Sicherheit an der Hardware.

Reproduktion (jeweils neuer Zielordner; Linux-Dateirechte wie oben):

```bash
docker compose -f compose.robotics-sim.yaml run --build --rm --entrypoint python sim /opt/osip/marker_lab/refinement.py --split development --output /output/mein-lm-dev
docker compose -f compose.robotics-sim.yaml run --rm --entrypoint python sim /opt/osip/marker_lab/refinement.py --split holdout --output /output/mein-lm-test
```

`report.json` enthält den Paarvergleich pro Fall und Seed sowie Quell- und
Artefakthashes. Die Unterordner für IPPE und LM enthalten Aufnahmen, Labels,
OSIP-Antworten und `pairs.json`; über Seed und Paar-ID lassen sich verlorene
und zurückgewonnene Konflikte einzeln nachvollziehen. Status 0 bedeutet
vollständig ausgewertet, nicht bestanden. Der Versuch misst keine
Verarbeitungslatenz. Bei weiteren Änderungen diese Seeds nicht mehr als
unabhängige Prüfung verwenden.

## Stresstest und zusätzliche Rechenzeit

Für `marker-refinement-stress/1` blieben beide Solver und die Konfliktregel
unverändert. Neue relative Blickwinkel entstanden durch Marker-Neigungen von
−18°, 2° und 55° gegenüber demselben Kameraträger. Getestet wurden unabhängige
gaußsche Pixelfehler je Ecke mit Standardabweichung (x, y): niedrig
(0,08; 0,08), hoch (0,50; 0,50) und richtungsabhängig (0,12; 0,60).
Innerhalb einer Rauschbedingung sehen beide Varianten nachweislich identische
Pixel. Dieselben vier neuen Seeds (2053, 2063, 2069, 2081) werden über die
Rauschbedingungen gepaart: 8 Wiederholungen je Zelle, 1.440 Paare insgesamt.
Keine Änderungen an Schwelle oder Solver nach dieser Auswertung.

| Eingebrachter Fehler (je 288 Paare) | Art der Fehlentscheidung | IPPE | IPPE + LM |
|---|---|---:|---:|
| Keiner | Fehlalarm | 40 | 10 |
| 49 mm | Fehlalarm | 45 | 15 |
| 4,9° | Fehlalarm | 134 | 100 |
| 51 mm | Konflikt übersehen | 3 | 4 |
| 5,1° | Konflikt übersehen | 12 | 15 |

**Einzelfälle:** Elf von IPPE erkannte Konflikte gehen mit LM verloren,
sieben zuvor übersehene werden erkannt. Unten jeweils gemessener Abstand und
Winkel vor/nach der Verfeinerung; die Zeilen sind über Rauschen, Seed und ID
eindeutig. Bei niedrigem Rauschen ging kein zuvor erkannter Konflikt verloren.

| Rauschen | Seed / Paar-ID | Neigung | Eingriff | Winkel vorher / nachher (°) | Abstand vorher / nachher (mm) |
|---|---|---:|---|---:|---:|
| hoch | 2053 / p0006_b | 2° | 5,1° | 7,75 / 4,79 | 1,71 / 2,44 |
| hoch | 2053 / p0010_b | 2° | 5,1° | 8,33 / 4,66 | 3,68 / 2,57 |
| hoch | 2053 / p0027_b | 2° | 5,1° | 8,05 / 4,96 | 3,84 / 5,90 |
| hoch | 2053 / p0049_b | 2° | 51 mm | 5,75 / 1,59 | 49,09 / 49,50 |
| hoch | 2063 / p0076_b | −18° | 5,1° | 5,10 / 4,95 | 4,36 / 3,05 |
| hoch | 2069 / p0064_b | 2° | 51 mm | 8,63 / 2,30 | 48,55 / 49,95 |
| hoch | 2081 / p0030_b | 55° | 51 mm | 0,90 / 1,04 | 50,02 / 49,88 |
| richtungsabhängig | 2053 / p0010_b | 2° | 5,1° | 6,53 / 4,97 | 0,75 / 1,80 |
| richtungsabhängig | 2053 / p0027_b | 2° | 5,1° | 6,45 / 4,86 | 2,69 / 3,84 |
| richtungsabhängig | 2069 / p0066_b | −18° | 5,1° | 5,17 / 4,99 | 0,75 / 0,74 |
| richtungsabhängig | 2081 / p0096_b | −18° | 5,1° | 5,22 / 4,91 | 0,98 / 0,72 |

Bei zwei der drei 51-mm-Verluste hatte IPPE **nur wegen des geschätzten
Winkels** Alarm ausgelöst; beide Schätzer blieben beim Abstand unter 50 mm.
Im dritten Fall kippte der Abstand selbst von 50,02 auf 49,88 mm. Das erklärt
die konkrete Entscheidung, nicht die Ursache eines realen Kalibrierfehlers.

**Zeitmessung je Kamerabild** auf Intel Xeon W-2133, Linux/WSL2, OpenCV
4.14.0.94, ein OpenCV-Thread. Gemessen mit monotoner Wanduhr um den
Solveraufruf einschließlich Ergebnisprüfung, ohne Simulation, Replay, I/O oder
Frame-Transformation. Nach 128 Aufwärmaufrufen je Variante: 2.880 identische
Pixelbeobachtungen, sechs Durchgänge in gemischter Reihenfolge; jede Variante
startet bei jedem Bild dreimal zuerst. 17.280 Messungen je Variante:

| Dauer in µs | p50 | p95 | p99 |
|---|---:|---:|---:|
| IPPE | 15,9 | 36,4 | 55,0 |
| IPPE + LM | 103,7 | 230,1 | 382,2 |
| Mehrzeit, je Bild und Durchgang gepaart | 85,0 | 199,8 | 340,7 |

Der Median der gepaarten Mehrzeit lag je Durchgang zwischen 78 und 98 µs.
Dies ist weder eine Ende-zu-Ende-Latenz noch eine Echtzeitgarantie. **Keine
Übernahme:** Weniger Fehlalarme allein erfüllen das unveränderte Ziel nicht.

```bash
docker compose -f compose.robotics-sim.yaml run --build --rm --entrypoint python sim /opt/osip/marker_lab/stress.py --output /output/mein-stresstest
```

Neuen Zielordner verwenden. `report.json` enthält alle Zellen und Hashes;
`changed-verdicts.json` enthält alle Urteilswechsel (neu übersehen:
`before == "tp" && after == "fn"`). `latency-ns.npy` enthält die Rohzeiten
als int64-Nanosekunden [Durchgang, Kamerabild, Variante (IPPE, LM)]; Bildindex
folgt der Reihenfolge von Rauschbedingungen, Seeds, Paaren und Kameras A/B
im Lauf. Der Zeitbefund gilt nur für diese Maschine und Last.

## Nächster Realitätsabgleich

1. Vor Lieferung: bisheriges Werkzeug auf denselben Simulationsaufnahmen auswerten. In beiden Armen Fehlalarme, übersehene Konflikte und menschliche Diagnosezeit getrennt berichten.
2. Sobald Kameras und Montage feststehen: gemessene Intrinsik, Extrinsik und Trägerbewegung einsetzen. Heute werden bekannte Ecken projiziert, keine RGB-Bilder detektiert. Verdeckung, Licht, Linsenverzeichnung und Bewegungsschärfe sind nicht validiert; einen Bilddetektor zunächst separat mit gerenderten Bildern prüfen.
3. Nach Lieferung: eine freigegebene, rein beobachtende interne Aufnahme zurückspielen. Rauschen, Laufzeiten und Ausfallmuster gegen die Simulation prüfen, ohne die gehaltene Testmenge zum Nachjustieren zu verwenden. Falls ROS eingesetzt wird, erst dann einen Adapter mit einer [unterstützten ROS-/Gazebo-Kombination](https://gazebosim.org/docs/jetty/ros_installation/) gegen denselben Aufnahmevertrag prüfen. Keine Motoranbindung oder Safety-Freigabe aus diesem Versuch ableiten.
