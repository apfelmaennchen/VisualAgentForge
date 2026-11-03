---
name: Zeugnis – Form und Aufbau prüfen
description: Prüft Zeugnisart, Aufbau, Form und unzulässige Inhalte eines Arbeitszeugnisses.
input_variables:
  - zeugnis
output_format: json
output_schema:
  type: object
  properties:
    zeugnisart:
      type: string
      enum: [einfaches Zeugnis, qualifiziertes Zeugnis, Zwischenzeugnis, Ausbildungszeugnis, unklar]
    maengel:
      type: array
      items:
        type: object
        properties:
          punkt: {type: string, description: "z. B. Datum, Unterschrift, Aufgaben, Zeitform"}
          befund: {type: string}
        required: [punkt, befund]
    unzulaessig:
      type: array
      items: {type: string}
      description: Wörtliche Zitate von Inhalten, die nicht hineingehören
    am_original_pruefen:
      type: array
      items: {type: string}
      description: Was der Text nicht zeigt (Briefkopf, Unterschrift)
  required: [zeugnisart, maengel, unzulaessig, am_original_pruefen]
---
Lade den Skill `zeugnis_form` und geh seine Checkliste (1-5) einmal
durch: Zeugnisart, fehlende Teile, Form im Text, unzulässige Inhalte (nur
wörtlich im Text Stehendes), was am Original zu prüfen ist. Je Punkt ein
kurzer Befund; keine Rechtsfragen, keine weiteren Dateien laden.

<zeugnis>
{{ zeugnis }}
</zeugnis>
