# Automatizovaný sklad - Simulační model

## Přehled projektu

Simulace automatizovaného skladu pomocí **SimPy** (diskrétní simulace) s **3D vizualizací** v Panda3D.

### Cíl simulace
Najít optimální konfiguraci skladu - počet robotů, stanic, rozměry - aby systém zvládal příchozí objednávky bez hromadění fronty.

---

## Architektura systému

```
┌─────────────────────────────────────────────────────────────────┐
│                         SKLAD                                    │
│  ┌─────────┐    ┌─────────────────────────┐    ┌─────────────┐  │
│  │ PŘÍJEM  │───>│      REGÁLY             │───>│  EXPEDICE   │  │
│  │ (zelená)│    │  (rows × cols × levels) │    │  (červená)  │  │
│  └─────────┘    └─────────────────────────┘    └─────────────┘  │
│       │                    │                          ▲         │
│       │         ┌──────────┴──────────┐               │         │
│       │         │                     │               │         │
│       ▼         ▼                     ▼               │         │
│  ┌─────────────────┐           ┌─────────────┐        │         │
│  │   AGV ROBOTY    │──────────>│  PICKING    │────────┘         │
│  │  (žluté kostky) │           │  STATIONS   │                  │
│  └─────────────────┘           │  (balení)   │                  │
│       │                        └─────────────┘                  │
│       ▼                                                         │
│  ┌─────────────┐                                                │
│  │  NABÍJECÍ   │                                                │
│  │  STANICE    │                                                │
│  └─────────────┘                                                │
└─────────────────────────────────────────────────────────────────┘
```

---

## Hlavní komponenty

### 1. Regálový systém (Storage)

```python
# Struktura: řady × sloupce × patra
ROWS = 8       # Hloubka skladu (Y osa)
COLS = 16      # Šířka skladu (X osa)
LEVELS = 3     # Výška - počet pater (Z osa)

# Celková kapacita = ROWS × COLS × LEVELS
# Příklad: 8 × 16 × 3 = 384 skladových pozic
```

**Layout skladu:**
- Regály jsou uspořádány v párech
- Mezi každým párem je ulička pro průjezd AGV
- Dole je hlavní ulička spojující všechny části

### 2. AGV Roboty (Automated Guided Vehicles)

Autonomní vozíky, které:
- Přepravují zboží mezi stanicemi a regály
- Mají baterii (musí se nabíjet)
- Mohou se porouchat

```python
NUM_AGVS = 5              # Počet robotů
AGV_SPEED = 3.0           # Rychlost (m/s)
AGV_BATTERY_DRAIN = 0.05  # Spotřeba baterie na metr
AGV_LOW_BATTERY = 25.0    # Práh pro nabíjení (%)
```

**Stavy AGV:**
| Stav | Barva | Popis |
|------|-------|-------|
| IDLE | Žlutá | Čeká na úkol |
| MOVING | Modrá | Jede k cíli |
| PICKING | Zelená | Vyzvedává zboží |
| DROPPING | Oranžová | Ukládá zboží |
| CHARGING | Azurová | Nabíjí se |
| BROKEN | Červená | Porouchaný |

### 3. Stanice

| Stanice | Barva | Funkce |
|---------|-------|--------|
| Příjem (Receiving) | Zelená | Sem přijíždí nové zboží |
| Picking | Šedá | Balení objednávek |
| Expedice | Červená | Odesílání objednávek |
| Nabíjecí | Žlutá | Dobíjení baterií AGV |

---

## Procesy simulace

### Proces 1: Příjem zboží

```
Zboží přijede → AGV ho vyzvedne → Odveze do regálu → Uloží
```

**Parametry:**
```python
RECEIVING_INTERVAL = 2.0   # Jak často přijíždí dávky (sekundy)
RECEIVING_BATCH_MIN = 3    # Minimální velikost dávky
RECEIVING_BATCH_MAX = 8    # Maximální velikost dávky
MAX_STORAGE_UTIL = 0.8     # Zastaví příjem při 80% zaplnění
```

### Proces 2: Objednávky

```
Objednávka → AGV vyzvedne z regálu → Picking station → Expedice
```

**Parametry:**
```python
ORDER_INTERVAL = 15.0      # Jak často přichází objednávky
ORDER_MIN_ITEMS = 1        # Min položek na objednávku
ORDER_MAX_ITEMS = 5        # Max položek na objednávku
```

### Proces 3: Nabíjení

```
Baterie < 25% → AGV jede k nabíječce → Nabíjí se → Pokračuje v práci
```

---

## Úzká hrdla (Bottlenecks)

### Co způsobuje fronty:

1. **Málo AGV robotů**
   - Symptom: Hodně objednávek čeká, roboti pořád jedou
   - Řešení: Zvýšit `NUM_AGVS`

2. **Málo picking stanic**
   - Symptom: Roboti čekají u picking stanic
   - Řešení: Zvýšit `PICKING_STATIONS`

3. **Málo nabíjecích stanic**
   - Symptom: Roboti čekají na nabíjení
   - Řešení: Zvýšit `CHARGING_STATIONS`

4. **Příliš rychlý příjem zboží**
   - Symptom: Sklad se rychle plní
   - Řešení: Zvýšit `RECEIVING_INTERVAL`

5. **Příliš mnoho objednávek**
   - Symptom: Fronta roste neustále
   - Řešení: Snížit `ORDER_INTERVAL` nebo přidat roboty

---

## Konfigurace

### Soubor config.py

```python
# ========== HLAVNÍ KONFIGURACE ==========

# SKLAD
ROWS = 8              # Řady regálů
COLS = 16             # Sloupce regálů
LEVELS = 3            # Patra

# AGV
NUM_AGVS = 5          # Počet robotů ← KLÍČOVÝ PARAMETR

# STANICE
CHARGING_STATIONS = 2 # Nabíjecí stanice
PICKING_STATIONS = 2  # Balicí stanice

# PROVOZ
RECEIVING_INTERVAL = 2.0   # Příjem zboží
ORDER_INTERVAL = 15.0      # Objednávky
```

### Předdefinované šablony

| Šablona | Popis | Použití |
|---------|-------|---------|
| `default` | Vyvážená konfigurace | Běžný provoz |
| `small` | Malý sklad (4×8×2) | Testování |
| `large` | Velký sklad (12×24×4) | Vysoká kapacita |
| `stress_test` | 3 AGV, hodně objednávek | Hledání limitů |
| `high_throughput` | 8 AGV, rychlejší | Maximální výkon |

---

## Spuštění

### Interaktivní menu
```bash
python main.py
```

### S vlastní konfigurací (z config.py)
```bash
python main.py -q
# nebo
python main.py --quick
```

### S konkrétní šablonou
```bash
python main.py -t stress_test
python main.py -t large
```

### Bez vizualizace (rychlejší)
```bash
python main.py --headless
```

---

## Ovládání vizualizace

| Klávesa | Akce |
|---------|------|
| Myš + LMB | Rotace kamery |
| Kolečko | Zoom |
| W/A/S/D | Posun kamery |
| Space | Pauza/Pokračovat |
| +/- | Rychlost simulace |
| R | Reset kamery |
| ESC | Ukončit |

---

## Statistiky (HUD)

```
Time: 125.3s              ← Simulační čas
Items: 45 in / 23 out     ← Přijato / Expedováno
Orders: 12 done, 3 pending ← Objednávky hotové / čekající
Storage: 67.5%            ← Zaplnění skladu
Speed: 10.0x              ← Rychlost simulace
```

---

## Struktura kódu

```
warehouse_sim/
├── main.py              # Spouštěcí soubor, menu
├── config.py            # Konfigurace (UPRAV ZDE!)
├── warehouse_model.py   # Simulační model (SimPy)
├── visualization.py     # 3D vizualizace (Panda3D)
└── DOKUMENTACE.md       # Tento soubor
```

### warehouse_model.py - klíčové třídy

| Třída | Popis |
|-------|-------|
| `Warehouse` | Hlavní model skladu |
| `AGV` | Robot - pohyb, baterie, stavy |
| `StorageSlot` | Pozice v regálu |
| `Order` | Objednávka |
| `Item` | Položka zboží |

### Hlavní procesy (generátory SimPy)

```python
def receiving_process(self):
    """Příjem zboží - běží neustále"""

def order_generation_process(self):
    """Generování objednávek"""

def order_fulfillment_process(self, order):
    """Zpracování jedné objednávky"""

def agv_charging_process(self):
    """Kontrola a nabíjení AGV"""
```

---

## Experimenty

### Experiment 1: Vliv počtu robotů

| AGV | Fronta po 1h | Poznámka |
|-----|--------------|----------|
| 3 | 15+ | Nestíhá |
| 5 | 5-8 | Hraniční |
| 8 | 0-2 | Optimální |
| 10 | 0 | Předimenzováno |

### Experiment 2: Vliv picking stanic

| Stanice | Efekt |
|---------|-------|
| 1 | Úzké hrdlo, roboti čekají |
| 2 | Lepší, občas fronta |
| 4 | Plynulý provoz |

### Experiment 3: Stresový test

```python
# config.py pro stress test
NUM_AGVS = 3
PICKING_STATIONS = 1
RECEIVING_INTERVAL = 0.5  # Hodně zboží
ORDER_INTERVAL = 5.0      # Hodně objednávek
```

Výsledek: Fronta rychle roste → systém je poddimenzovaný.

---

## Možná rozšíření

1. **Prioritní objednávky** - EXPRESS objednávky předbíhají
2. **Více typů zboží** - různé velikosti, váhy
3. **Kolize AGV** - detekce a vyhýbání
4. **Sezónní výkyvy** - různá intenzita během dne
5. **Údržba** - plánované odstávky
6. **Náklady** - ekonomický model

---

## Závěr

Simulace ukazuje, že:

1. **Počet AGV je klíčový** - příliš málo = fronty, příliš mnoho = nevyužité
2. **Picking stations jsou často bottleneck** - snadno se přehlédnou
3. **Systém se musí dimenzovat na špičky**, ne na průměr
4. **Vizualizace pomáhá** identifikovat problémy

### Optimální konfigurace (pro tento model)

Pro sklad 8×16×3 (384 slotů):
- **6-8 AGV robotů**
- **3-4 picking stations**
- **2-3 nabíjecí stanice**
- Příjem: interval 2s
- Objednávky: interval 12-15s
