"""
Konfigurace simulace skladu
===========================

RYCHLÁ ÚPRAVA: Změň hodnoty níže a spusť simulaci.
"""

# ============================================================================
#                        HLAVNÍ KONFIGURACE - UPRAV ZDE
# ============================================================================

# SKLAD - rozměry
ROWS = 4             # Počet řad regálů (hloubka)
COLS = 4             # Počet sloupců regálů (šířka)
LEVELS = 2            # Počet pater (výška)

# AGV ROBOTY
NUM_AGVS = 15          # Počet robotů - KLÍČOVÝ PARAMETR!
AGV_SPEED = 3.0       # Rychlost (m/s)
AGV_BATTERY_DRAIN = 0.05  # Spotřeba baterie na metr (%)
AGV_CHARGE_RATE = 2.0     # Rychlost nabíjení (%/s)
AGV_LOW_BATTERY = 25.0    # Kdy jít nabíjet (%)
AGV_BREAKDOWN_PROB = 0.0002  # Pravděpodobnost poruchy

# STANICE
CHARGING_STATIONS = 2    # Nabíjecí stanice
PICKING_STATIONS = 4    # Balicí stanice

# PŘÍJEM ZBOŽÍ
RECEIVING_INTERVAL = 1.0   # Interval mezi dávkami (s) - nižší = více zboží
RECEIVING_BATCH_MIN = 3    # Min velikost dávky
RECEIVING_BATCH_MAX = 8    # Max velikost dávky
MAX_STORAGE_UTIL = 0.9     # Max zaplnění skladu (0-1)

# OBJEDNÁVKY
ORDER_START_DELAY = 30.0   # Čekání před první objednávkou (s)
ORDER_INTERVAL = 10.0      # Interval mezi objednávkami (s) - nižší = více objednávek
ORDER_MIN_ITEMS = 1        # Min položek na objednávku
ORDER_MAX_ITEMS = 5        # Max položek na objednávku

# SIMULACE
SIMULATION_SPEED = 10.0    # Rychlost vizualizace (1=realtime, 10=10x)
HEADLESS_DURATION = 3600   # Délka simulace bez vizualizace (s)


# ============================================================================
#                        PŘEDDEFINOVANÉ ŠABLONY
# ============================================================================

TEMPLATES = {
    'default': {
        'name': 'Výchozí',
        'rows': 8, 'cols': 16, 'levels': 3,
        'num_agvs': 5, 'charging_stations': 2, 'picking_stations': 2,
        'receiving_interval': 2.0, 'order_interval': 15.0,
    },
    'small': {
        'name': 'Malý sklad',
        'rows': 4, 'cols': 8, 'levels': 2,
        'num_agvs': 2, 'charging_stations': 1, 'picking_stations': 1,
        'receiving_interval': 3.0, 'order_interval': 20.0,
    },
    'large': {
        'name': 'Velký sklad',
        'rows': 12, 'cols': 24, 'levels': 4,
        'num_agvs': 10, 'charging_stations': 4, 'picking_stations': 4,
        'receiving_interval': 1.5, 'order_interval': 10.0,
    },
    'stress_test': {
        'name': 'Stresový test',
        'rows': 6, 'cols': 12, 'levels': 3,
        'num_agvs': 3, 'charging_stations': 1, 'picking_stations': 1,
        'receiving_interval': 0.5, 'order_interval': 5.0,
    },
    'high_throughput': {
        'name': 'Vysoký průtok',
        'rows': 8, 'cols': 16, 'levels': 3,
        'num_agvs': 8, 'charging_stations': 4, 'picking_stations': 4,
        'receiving_interval': 1.0, 'order_interval': 8.0,
        'agv_speed': 4.0, 'agv_charge_rate': 3.0,
    },
}


# ============================================================================
#                        INTERNÍ KÓD (nemusíš měnit)
# ============================================================================

from dataclasses import dataclass, field
from typing import List


@dataclass
class WarehouseConfig:
    rows: int = 8
    cols: int = 16
    levels: int = 3

    @property
    def total_slots(self) -> int:
        return self.rows * self.cols * self.levels


@dataclass
class AGVConfig:
    num_agvs: int = 5
    speed: float = 3.0
    battery_drain_per_meter: float = 0.05
    battery_drain_per_pick: float = 1.0
    charge_rate: float = 2.0
    low_battery_threshold: float = 25.0
    critical_battery_threshold: float = 15.0
    breakdown_probability: float = 0.0002
    repair_time_min: float = 15.0
    repair_time_max: float = 45.0


@dataclass
class StationConfig:
    num_charging_stations: int = 2
    num_picking_stations: int = 2
    receiving_dock_capacity: int = 4
    expedition_dock_capacity: int = 4
    maintenance_crew_size: int = 3


@dataclass
class ReceivingConfig:
    interval: float = 2.0
    batch_min: int = 3
    batch_max: int = 8
    max_utilization: float = 0.8


@dataclass
class OrderConfig:
    start_delay: float = 30.0
    min_items: int = 1
    max_items: int = 5
    base_interval: float = 15.0
    min_stock_for_orders: int = 10
    priority_weights: List[float] = field(default_factory=lambda: [0.1, 0.6, 0.25, 0.05])


@dataclass
class SimulationConfig:
    visualization_speed: float = 10.0
    headless_duration: int = 3600


@dataclass
class Config:
    warehouse: WarehouseConfig = field(default_factory=WarehouseConfig)
    agv: AGVConfig = field(default_factory=AGVConfig)
    stations: StationConfig = field(default_factory=StationConfig)
    receiving: ReceivingConfig = field(default_factory=ReceivingConfig)
    orders: OrderConfig = field(default_factory=OrderConfig)
    simulation: SimulationConfig = field(default_factory=SimulationConfig)

    def print_summary(self):
        print(f"  Sklad: {self.warehouse.rows}×{self.warehouse.cols}×{self.warehouse.levels} = {self.warehouse.total_slots} slotů")
        print(f"  AGV: {self.agv.num_agvs} robotů, {self.agv.speed} m/s")
        print(f"  Stanice: {self.stations.num_charging_stations} nabíjecích, {self.stations.num_picking_stations} balicích")
        print(f"  Příjem: ~{self.receiving.interval}s, Objednávky: ~{self.orders.base_interval}s")


def get_config_from_globals() -> Config:
    """Vytvoří Config z globálních proměnných nahoře v souboru"""
    return Config(
        warehouse=WarehouseConfig(rows=ROWS, cols=COLS, levels=LEVELS),
        agv=AGVConfig(
            num_agvs=NUM_AGVS,
            speed=AGV_SPEED,
            battery_drain_per_meter=AGV_BATTERY_DRAIN,
            charge_rate=AGV_CHARGE_RATE,
            low_battery_threshold=AGV_LOW_BATTERY,
            breakdown_probability=AGV_BREAKDOWN_PROB,
        ),
        stations=StationConfig(
            num_charging_stations=CHARGING_STATIONS,
            num_picking_stations=PICKING_STATIONS,
        ),
        receiving=ReceivingConfig(
            interval=RECEIVING_INTERVAL,
            batch_min=RECEIVING_BATCH_MIN,
            batch_max=RECEIVING_BATCH_MAX,
            max_utilization=MAX_STORAGE_UTIL,
        ),
        orders=OrderConfig(
            start_delay=ORDER_START_DELAY,
            base_interval=ORDER_INTERVAL,
            min_items=ORDER_MIN_ITEMS,
            max_items=ORDER_MAX_ITEMS,
        ),
        simulation=SimulationConfig(
            visualization_speed=SIMULATION_SPEED,
            headless_duration=HEADLESS_DURATION,
        ),
    )


def get_config(template_name: str = None) -> Config:
    """Získá konfiguraci - buď z šablony nebo z globálních proměnných"""
    if template_name and template_name in TEMPLATES:
        t = TEMPLATES[template_name]
        return Config(
            warehouse=WarehouseConfig(
                rows=t.get('rows', 8),
                cols=t.get('cols', 16),
                levels=t.get('levels', 3),
            ),
            agv=AGVConfig(
                num_agvs=t.get('num_agvs', 5),
                speed=t.get('agv_speed', AGV_SPEED),
                battery_drain_per_meter=t.get('agv_battery_drain', AGV_BATTERY_DRAIN),
                charge_rate=t.get('agv_charge_rate', AGV_CHARGE_RATE),
                low_battery_threshold=AGV_LOW_BATTERY,
                breakdown_probability=AGV_BREAKDOWN_PROB,
            ),
            stations=StationConfig(
                num_charging_stations=t.get('charging_stations', 2),
                num_picking_stations=t.get('picking_stations', 2),
            ),
            receiving=ReceivingConfig(
                interval=t.get('receiving_interval', 2.0),
                batch_min=RECEIVING_BATCH_MIN,
                batch_max=RECEIVING_BATCH_MAX,
                max_utilization=MAX_STORAGE_UTIL,
            ),
            orders=OrderConfig(
                start_delay=ORDER_START_DELAY,
                base_interval=t.get('order_interval', 15.0),
                min_items=ORDER_MIN_ITEMS,
                max_items=ORDER_MAX_ITEMS,
            ),
            simulation=SimulationConfig(
                visualization_speed=SIMULATION_SPEED,
                headless_duration=HEADLESS_DURATION,
            ),
        )
    return get_config_from_globals()


def list_templates():
    """Vypíše dostupné šablony"""
    print("\nDostupné šablony:")
    for key, t in TEMPLATES.items():
        print(f"  {key:15s} - {t['name']}")


# Pro zpětnou kompatibilitu
ACTIVE_CONFIG = get_config_from_globals()
