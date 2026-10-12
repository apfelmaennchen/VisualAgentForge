---
name: Zeugnis – Verhalten und Schluss prüfen
description: Bewertet Verhalten, Ausscheidensgrund und Schlussformel eines Arbeitszeugnisses mit Zitat und Note.
input_variables:
  - zeugnis
output_format: json
output_schema:
  type: object
  properties:
    verhalten:
      type: object
      properties:
        zitat: {type: string}
        note: {type: number, description: "1 bis 6"}
        fehlende_gruppen:
          type: array
          items: {type: string}
          description: Vorgesetzte, Kollegen, Kunden oder Mitarbeitende, die fehlen
        grund: {type: string}
      required: [zitat, note, fehlende_gruppen, grund]
    ausscheiden:
      type: object
      properties:
        zitat: {type: string, description: "Leer bei einem Zwischenzeugnis"}
        lesart: {type: string}
      required: [zitat, lesart]
    schluss:
      type: object
      properties:
        zitat: {type: string, description: "Leer, wenn es keine Schlussformel gibt"}
        note: {type: number, description: "1 bis 6"}
        fehlt:
          type: array
          items: {type: string, enum: [Bedauern, Dank, Wünsche]}
        grund: {type: string}
      required: [zitat, note, fehlt, grund]
  required: [verhalten, ausscheiden, schluss]
---
Lade den Skill `zeugnis_verhalten` und bewerte damit **Verhalten,
Ausscheidensgrund und Schlussformel** in diesem Arbeitszeugnis.

<zeugnis>
{{ zeugnis }}
</zeugnis>
