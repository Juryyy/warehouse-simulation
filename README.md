# Automatizovany sklad - SimPy simulace s 3D vizualizaci

Simulace automatizovaneho skladu (Amazon-style) s AGV roboty, regalovym systemem a 3D vizualizaci v Panda3D.

## Popis simulace

Simulace modeluje provoz moderniho automatizovaneho skladu, kde autonomni voziky (AGV) prepravi zbozi mezi prijmem, regaly, balicimi stanicemi a expedici.

### Co simulace dela

1. **Prijem zbozi**: Kazdych ~2 sekundy prijede davka 3-8 polozek. AGV robot jede na prijem, nabere polozku a odveze ji do nahodneho regalu.

2. **Objednavky**: Po 30 sekundach zacinaji prijimat objednavky (1-2 najednou). Kazda objednavka obsahuje 1-5 polozek ze skladu. Rychlost objednavek zavisi na zaplneni skladu.

3. **Vychystavani objednavek**:
   - AGV jede k regalu s polozkou
   - Vyzvedne polozku (picking)
   - Jede na balici stanici
   - Jede do expedice
   - Polozi balicek

4. **Nabijeni**: Kdyz baterie AGV klesne pod 25%, robot automaticky jede na nabijeci stanici.

5. **Poruchy**: Obcas se AGV poroucha (pravdepodobnost 0.02% na metr). Ceka na udrzbu (15-45 sekund).

## Struktura skladu

```
+------------------NABIJECI STANICE------------------+
|                                                     |
|   [reg][reg]  ULICKA  [reg][reg]  ULICKA  [reg]... |
|   [reg][reg]    |     [reg][reg]    |     [reg]... |
|   [reg][reg]    |     [reg][reg]    |     [reg]... |
|       ...      ...        ...      ...             |
|                                                     |
+================ HLAVNI ULICKA ====================+
|                                                     |
| PRIJEM        BALICI STANICE           EXPEDICE    |
| (zelena)         (modre)               (cervena)   |
+----------------------------------------------------+
```

### Ulickovy system

- Regaly jsou v parech (2 vedle sebe), mezi pary je ulicka
- AGV jezdi POUZE po ulickach, nikdy pres regaly
- Hlavni ulicka (horizontalni) spojuje vsechny vertikalni ulicky
- Pathfinding: AGV -> nejblizsi ulicka -> hlavni ulicka -> cilova ulicka -> regal

### Stanice

| Stanice | Barva | Pozice | Funkce |
|---------|-------|--------|--------|
| Prijem | Zelena | Vlevo dole | Nove zbozi prichazi do skladu |
| Expedice | Cervena | Vpravo dole | Hotove objednavky odchazi |
| Balici | Modra | Uprostred dole | Priprava objednavek k odeslani |
| Nabijeci | Zluta | Nahore v ulickach | Dobijeni baterii AGV |

## Komponenty simulace

### AGV roboti

- Autonomni preprava polozek
- Baterie s realistickym vybijanim (0.05%/metr) a nabijanim (2%/s)
- Rychlost: 3 m/s
- Stavy: idle, moving, picking, dropping, charging, broken, maintenance
- Nahodne poruchy s volanim udrzby

### Typy polozek

| Typ | Vaha | Cas pickingu | Poznamka |
|-----|------|--------------|----------|
| SMALL | 1 | 1.0s | Male, lehke |
| MEDIUM | 2 | 1.5s | Stredni |
| LARGE | 4 | 2.0s | Velke |
| FRAGILE | 1 | 2.5s | Krehke - ukladaji se dole |
| HEAVY | 8 | 3.0s | Tezke - ukladaji se dole |

### Priority objednavek

- LOW (10%) - nizka priorita
- NORMAL (60%) - bezna priorita
- HIGH (25%) - vysoka priorita
- EXPRESS (5%) - expresni

## Spusteni

### S vizualizaci (vychozi)
```bash
python main.py
```

### Bez vizualizace (headless) - pro testovani
```bash
python main.py --headless --duration 600
```

### S vlastni konfiguraci
```bash
python main.py --rows 12 --cols 24 --levels 3 --agvs 10
```

### Interaktivni konfigurace
```bash
python main.py --config
```

## Ovladani vizualizace

| Klavesa | Akce |
|---------|------|
| Mys + LMB | Rotace kamery |
| Kolecko mysi | Zoom |
| W/A/S/D | Posun kamery |
| Space | Pauza/Pokracovat |
| +/- | Rychlost simulace |
| R | Reset kamery |
| ESC | Ukoncit |

## Barevne kodovani AGV

| Barva svetla | Stav |
|--------------|------|
| Zelena | Idle (ceka na ukol) |
| Modra | Moving (presun) |
| Zluta | Picking/Charging |
| Oranzova | Dropping |
| Cervena | Broken (porucha) |
| Fialova | Maintenance (oprava) |

## Technicky popis

### Real-time interpolace pohybu

AGV roboti se pohybuji plynule diky interpolaci pozice:
- Kazdy segment cesty ma `start_pos`, `end_pos`, `start_time`, `end_time`
- Vizualizace pocita aktualni pozici: `progress = (now - start_time) / (end_time - start_time)`
- Pozice = linearne interpolovana mezi start a end

### Paralelni zpracovani

- Prijem zbozi spousti paralelni procesy pro kazdou polozku
- Vice objednavek se zpracovava soucasne
- AGV pro vychystavani maji prioritu (parametr `for_picking=True`)

### Prevence race conditions

- AGV ma `busy` flag - zamkne se pri prideleni ukolu
- Sloty maji `reserved` flag - zamknou se pri rezervaci
- Kontrola existence polozky pred pickingem

## Statistiky

Simulace sleduje:
- Pocet prijatych/expedovanych polozek
- Dokoncene/cekajici objednavky
- Prumerny cas zpracovani objednavky
- Vyuziti skladu (%)
- Stavy AGV robotu
- Pocet poruch a oprav
- Ujeta vzdalenost jednotlivych AGV
- Stav baterie

## Struktura projektu

```
warehouse_sim/
├── main.py              # Hlavni spousteci soubor s CLI
├── warehouse_model.py   # SimPy model skladu (~800 radku)
│   ├── Position         # Datova trida pro pozici
│   ├── Item             # Polozka ve skladu
│   ├── StorageSlot      # Slot v regalu
│   ├── Order            # Objednavka
│   ├── AGV              # Autonomni vozik
│   └── Warehouse        # Hlavni model skladu
├── visualization.py     # Panda3D 3D vizualizace (~800 radku)
│   └── WarehouseVisualization
├── requirements.txt     # Zavislosti
└── README.md           # Tato dokumentace
```

## Pozadavky

- Python 3.10+
- simpy >= 4.1.1
- panda3d >= 1.10.14
- numpy >= 1.24.0

## Instalace

```bash
pip install -r requirements.txt
```

## Doporucene konfigurace

### Mala demonstrace (rychle)
```bash
python main.py --rows 8 --cols 16 --levels 3 --agvs 5
```

### Stredni sklad
```bash
python main.py --rows 12 --cols 24 --levels 3 --agvs 10
```

### Velky sklad (narocne na vykon)
```bash
python main.py --rows 15 --cols 30 --levels 4 --agvs 15
```

## Zname problemy a reseni

### Problem: AGV jezdily pres regaly
**Reseni**: Implementovan ulickovy system s pathfindingem po ulickach

### Problem: Pozice AGV se aktualizovaly skokove
**Reseni**: Pridana real-time interpolace pohybu

### Problem: Prilis mnoho objednavek, malo zbozi
**Reseni**: Objednavky se generuji az kdyz je na sklade dost polozek (min. 10)

### Problem: Vsechna AGV skladovala, zadne nevychystavalo
**Reseni**: Paralelni procesy + priorita pro vychystavani

### Problem: Nabijeci stanice prekryty s balicimi
**Reseni**: Nabijeci stanice presunuty na horni konec ulicek

## Autor

MS Projekt - Modelovani a Simulace
