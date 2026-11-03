---
name: Zeugnis – Warnsignale suchen
description: Sucht versteckte Kritik in einem Arbeitszeugnis (Auslassungen, Abschwächungen, Codesätze) mit Zitat und Sicherheit.
input_variables:
  - zeugnis
output_format: json
output_schema:
  type: object
  properties:
    befunde:
      type: array
      items:
        type: object
        properties:
          technik:
            type: string
            enum: [Auslassung, Abschwächung, Negation, Bemühen, Passiv, Nebensachen, Widerspruch, Knappheit, Codesatz, Form]
          zitat:
            type: string
            description: Wörtlich; bei einer Auslassung, was fehlt
          deutung: {type: string}
          sicherheit:
            type: string
            enum: [hoch, mittel, gering]
        required: [technik, zitat, deutung, sicherheit]
  required: [befunde]
---
Lade den Skill `zeugnis_warnsignale` und suche damit **versteckte Kritik** in
diesem Arbeitszeugnis. Kein Befund ist auch ein Ergebnis: dann eine leere
Liste.

<zeugnis>
{{ zeugnis }}
</zeugnis>
