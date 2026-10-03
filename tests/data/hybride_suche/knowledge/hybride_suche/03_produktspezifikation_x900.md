# Produktspezifikation Modul X-900 (Seriennr. Rev-B)

Das Steuerungssystem X-900 operiert im Temperaturbereich von -20°C bis +65°C.
Bei Überschreiten der kritischen Schwelle von 70°C schaltet die Absicherungslogik (Fail-Safe Code FS-109) das Aggregat automatisch ab, um thermische Beschädigungen der Platine T-88 zu verhindern.
Ein manueller Reset kann erst nach Abkühlung auf unter 40°C via Modbus-Register 0x04F durchgeführt werden.
