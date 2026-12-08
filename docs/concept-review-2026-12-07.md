# Konzeptreview: Was OSIP heute belegt

**Stand: 7. Dezember 2026.** Geprüfte Implementierung:
[`fbf7c16`](https://github.com/kirchherr/OSIP/commit/fbf7c1683c446adbbd968cab3490db528cbee579).
Gegenstand sind die Referenzruntime, ihre öffentlichen Verträge und die Aussagen
im Masterplan. Kein Hardwaretest, Sicherheitsaudit oder Konformitätsgutachten.

**Nachtrag nach diesem Review:** Manifest-Registrierung prüft jetzt die
Profilverträglichkeit; Replay bezieht Preconditions aus dem Szenario statt aus
Rooms-Defaults. Der [Benchmark](benchmark-runner.md) bindet Berichte jetzt an
HEAD und SHA-256 und misst die Dauer von Ingestion bis Entscheidung separat.
Das zweite registrierte Profil ist jetzt als [Robotik-Pilot](robotics-pilot.md)
lokal auslieferbar. Die Tabelle unten dokumentiert den oben angegebenen Commit,
nicht diese späteren Änderungen.
Die [fortgeschriebene Architekturentscheidung](core-concept.md#what-belongs-in-osip)
und Masterplan §30 beschreiben den neueren Stand.

## Befunde nach Priorität

| Priorität | Beobachtung und Konsequenz | Woran die Lücke geschlossen erkennbar ist |
| --- | --- | --- |
| Hoch vor Fremdprofilen | Der [Gateway](../packages/gateway/omnisense_gateway/state.py) bindet ein Profil für Fusion und Policy. Bei Plug-in-Registrierung übernimmt er aber die Capability ohne Abgleich mit `manifest.application_profiles`. Nur die [Listenabfrage](../packages/model_plugins/omnisense_model_plugins/registry.py) filtert nach Profil. Ein Manifest für ein anderes Profil kann so zur Ingestion zugelassen werden. | Inkompatible Erstregistrierung **und** Ersetzung vor jeder Zustandsänderung ablehnen; bisherige gültige Registrierung bleibt erhalten. Leere Liste als profilübergreifend testen. Direkte Capability-Registrierung getrennt als Vertrauensgrenze definieren. |
| Hoch vor Leistungsbehauptungen | Der [Runner](../packages/benchmarks/omnisense_benchmarks/runner.py) verwendet `published.at_ms`: Zeitpunkt des ersten erwarteten Kontexts bzw. Vorschlags auf der **Szenario-Uhr**. Die [Gateway-Metrik](gateway-api.md#runtime-metrics) zählt dagegen vom Modell gemeldete Latenz. Keine der beiden Zahlen misst die Dauer von Gateway-Eingang bis Vorschlag. | Drei Zeitgrößen separat benennen. Für Laufzeitbehauptungen monotone Start-/Endmessung, Last, Hardware, Warm-up, Stichprobengröße, Perzentile und Deadline-Verfehlungen publizieren; Szenariozeit als deterministisches CI-Kriterium behalten. |
| Hoch vor Ergebnisveröffentlichung | Das [Makefile](../Makefile) setzt lokal `local` und `--no-git-dirty`. Das [Publikationsgate](../packages/benchmarks/omnisense_benchmarks/publication.py) verwirft als unbekannte Revision nur `unknown`; es validiert Angaben, ermittelt aber weder Git-Zustand noch Artefaktinhalt. Bei parallelem Make sind Erzeugen und Prüfen unabhängige Voraussetzungen. Ein grünes Gate ist kein Herkunftsnachweis. | Explorative Läufe erlauben, aber Platzhalter bei Veröffentlichung ablehnen; Revision und Arbeitsbaum vor Ausgabe bestimmen, Berichte per Hash binden. Negativtests für geänderten Bericht und Dirty Tree; bei `make -j` nur das frisch erzeugte Manifest prüfen. |
| Mittel vor zweitem Referenzprofil | [Registry](../packages/profiles/omnisense_profiles/registry.py) und Gateway akzeptieren weitere Bundles, ausgeliefert wird nur `rooms`. Der [Benchmark](../packages/benchmarks/omnisense_benchmarks/runner.py) injiziert Rooms-Verfügbarkeitswerte auch bei fremden Profilen. Ein Gateway-Test mit `xxx` belegt Austauschbarkeit, keine Physical-AI-Validierung. | Gateway und Replay mit identischen expliziten Profil-Fakten testen. Erstes `physical-ai`-Szenario ohne Aktor: gleiche Evidenz ergibt gleiche Beobachtung; fehlender oder veralteter Sensor führt zu keiner Bewegungsfreigabe. |

## Implementierung und Entwurf

| Bereich | Nachweis heute | Nicht daraus ableiten |
| --- | --- | --- |
| OSIP Core | [Zehn exportierte Schema-Dateien](../protocols/schemas), Trace-/Korrelations-IDs und strukturierte Evidenz neben kompatiblen Label-Listen; [OpenAPI](../protocols/openapi/openapi.json) und [AsyncAPI](../protocols/asyncapi/asyncapi.json) sind maschinenlesbar. | Die im Masterplan aufgelisteten Endpunkte sind ein Zielkatalog, keine Liste laufender Dienste. `room` ist weiterhin Teil von Kontext und Topics; vollständige räumliche Domänenneutralität ist nicht belegt. |
| Rooms | Gateway prüft registrierte Modalität/Claims, fusioniert Kontext und liefert contractgebundene Vorschläge. Der [Command-Stub](../packages/decision_runtime/omnisense_decision/commands.py) kann Nachrichten erzeugen, hat aber keine physische Wirkung. | Ein Vorschlag ist weder Bestätigung noch Ausführungsquittung. Ein Safe-State-Label ist kein verifizierter Stopp. |
| Physical AI | [Profilentwurf](applications/physical-ai.md), Adapter-Codecs, QoS-Mappings und isolierte [Watchdog-Tests](../tests/unit/test_safety_watchdog.py). | Kein standardmäßig registriertes Robotikprofil, kein getesteter Sim2Real-Transfer und keine Echtzeit- oder Sicherheitszertifizierung. `xxx` bleibt ein Andockmuster. |
| Experience & Learning | Trace-IDs, Evidenz, Replay und ein [prüfendes Gate für Fusionskandidaten](../packages/context_engine/omnisense_context/learned_fusion.py). Das Gate wertet vorgelegte Evaluationen aus. | Kein produktiver Trace-zu-Dataset-Exporter, kein automatisches Training oder Deployment. Ein späterer Percept belegt keine kausale Wirkung einer Aktion. |
| Emergent Autonomy | [Entwurf für Zielhypothesen](emergent-autonomy.md) mit Ablauf, Profil und verbotenen Aktionen. | `goal.packet` ist nicht im [Schemaexport](../packages/osip/omnisense_osip/schema_export.py); es gibt keinen aktiven Zielgenerator oder alternativen Aktionspfad. |

## Reproduzierbare Basis

Am angegebenen Commit liefen mit der lokalen Python-Umgebung aus dem Lockfile
**244 Tests** erfolgreich (eine Deprecation-Warnung des HTTP-Testclients).
Der frisch ausgeführte Benchmark bestand **5/5 Rooms-Szenarien**:
vier Contract-Blocks, keine fehlenden oder unerwarteten Kontext-/Aktionslabels,
kein konfigurierter Safety-Check in diesen fünf Fällen. Watchdog-Tests sind ein
separater Nachweis. Die p95-Werte von je 250 ms beziehen sich auf Szenariozeit,
nicht auf Geräteleistung oder eine Fehlerrate im Feld.

Zum Nachprüfen den angegebenen Commit mit sauberem Arbeitsbaum auschecken.
Im Projektcontainer (`docker compose run --rm dev bash`) ausführen:

```sh
uv run --locked pytest
uv run --locked python scripts/run_benchmark.py \
  --git-commit fbf7c1683c446adbbd968cab3490db528cbee579 --no-git-dirty \
  --json-output /tmp/review.json --markdown-output /tmp/review.md \
  --manifest-output /tmp/review.manifest.json
```

Berichtswerte mit dem [Referenzbericht](results/latest.md) vergleichen, nicht
Zeitstempel oder Plattformdaten des Manifests. Die kleine, feste Suite ist ein
Regressionstest; sie erlaubt keine Aussage über unbekannte Umgebungen.

## Recherche und Architekturentscheidungen

Primärquellen geprüft am 7. Dezember 2026. Die folgenden Entscheidungen sind
**OSIP-Entscheidungen**, keine Behauptungen über erreichte Konformität.

| Quelle | Konsequenz für OSIP |
| --- | --- |
| [OpenAPI 3.2.1](https://spec.openapis.org/oas/v3.2.1.html), [AsyncAPI 3.1.0](https://www.asyncapi.com/docs/reference/specification/v3.1.0), [JSON Schema 2020-12](https://json-schema.org/draft/2020-12) | HTTP- und Ereignisexport stehen beide bei 3.1.0, OSIP-Schemas nutzen Draft 2020-12. OAS 3.2.1 ist eine externe Spezifikation, kein Grund, den Versionsstring ohne Generator-, Validator- und Clienttests zu ändern. |
| [WoT Thing Description 1.1](https://www.w3.org/TR/wot-thing-description11/), [SSN/SOSA](https://www.w3.org/TR/vocab-ssn/), [SSN-Arbeitsentwurf vom 2. Dezember 2026](https://www.w3.org/TR/2026/WD-vocab-ssn-2023-20261202/) | Eine Sensorbeobachtung und eine angebotene Geräteaktion separat auf OSIP abbilden. WoT beschreibt das Angebot, nicht die Berechtigung. Neue Ontologiebegriffe zunächst in einem versionierten Profil-Mapping testen; keinen Working Draft zur Core-Pflicht machen. |
| [OpenMetrics 1.0](https://prometheus.io/docs/specs/om/open_metrics_spec/), [ROS 2 QoS, Jazzy](https://github.com/ros2/ros2_documentation/blob/jazzy/source/Concepts/Intermediate/About-Quality-of-Service-Settings.rst) | Scrapeformat beibehalten. DDS-Reliability und Deadline sind unterschiedliche Einstellungen; inkompatible Profile können die Zustellung verhindern. Adapter sollen Kompatibilität, Datenalter und Deadline-Verfehlungen getrennt testen. |
| [ISO 10218-1:2025](https://www.iso.org/standard/73933.html), [ISO 10218-2:2025](https://www.iso.org/standard/73934.html) | Laut öffentlichen ISO-Beschreibungen beziehen sich die Teile auf Industrieroboter bzw. deren Anwendungen und Zellen. Vor Hardwareeinsatz Anwendungsbereich und unabhängige Schutzfunktion klären. Keine Klauselprüfung oder Übertragung auf beliebige Rooms-/Service-Robotik-Anwendungen. |
| [W3C PROV-O](https://www.w3.org/TR/prov-o/), [Fujimoto et al., ICML 2019](https://proceedings.mlr.press/v97/fujimoto19a.html) | Quelldaten, Ableitung und Verantwortliche getrennt speichern. Die Offline-RL-Studie zeigt Grenzen außerhalb beobachteter Aktionen. Deshalb Episoden statt Einzelpakete trennen, Aktionsabdeckung und fehlendes Feedback ausweisen; Korrelation allein nicht als Reward etikettieren. |
| [Millidge et al., Expected Free Energy](https://arxiv.org/abs/2004.08128), [Amodei et al., Concrete Problems in AI Safety](https://arxiv.org/abs/1606.06565) | Ein heuristischer Surprise-Score ist weder eine EFE-Berechnung noch ein Gütenachweis. Erste Goal-Evaluation nur offline: Informationsgewinn gegenüber einer festen Rückfrageregel prüfen; gezielt Fälle einschließen, in denen Nichtstun richtig ist. |

Für den ersten Physical-AI-Test ist die Methode von
[Fei et al., LIBERO-Plus](https://arxiv.org/abs/2510.13626) nützlich:
Die Autoren variieren unter anderem Kameraperspektive und Sensorrauschen.
Für OSIP folgt daraus ein kleinerer Versuch ohne Aktor: denselben
simulierten Weltzustand zweimal beobachten, jeweils nur Perspektive oder
Rauschen variieren und Bezugsrahmen, Seed und Unsicherheit protokollieren.
Prüfgröße ist, ob der Kontext nach Transformation konsistent bleibt oder bei
unbrauchbarer Evidenz als unsicher gemeldet wird. Resultate der Studie sind
keine Leistungswerte für OSIP.

Die priorisierte Umsetzung mit Abnahmebedingungen steht im
[Masterplan, Abschnitt 30](../Masterplan.md#30-aktuelle-priorität).
