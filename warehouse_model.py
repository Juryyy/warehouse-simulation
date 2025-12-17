"""
Automatizovaný sklad - SimPy simulační model
=============================================
Simulace zahrnuje:
- Regálový systém (řady × sloupce × patra)
- AGV roboty s bateriemi a nabíjením
- Příjem zboží, skladování, vychystávání, expedice
- Poruchy a údržba
- Optimalizace tras (A* pathfinding)
"""

import simpy
import random
import math
from dataclasses import dataclass, field
from typing import Optional, Callable, Union
from enum import Enum
import heapq

from config import Config


class OrderPriority(Enum):
    LOW = 1
    NORMAL = 2
    HIGH = 3
    EXPRESS = 4


class AGVState(Enum):
    IDLE = "idle"
    MOVING = "moving"
    PICKING = "picking"
    DROPPING = "dropping"
    CHARGING = "charging"
    BROKEN = "broken"
    MAINTENANCE = "maintenance"


class ItemType(Enum):
    SMALL = ("small", 1, 1.0)      # název, váha, čas pickingu
    MEDIUM = ("medium", 2, 1.5)
    LARGE = ("large", 4, 2.0)
    FRAGILE = ("fragile", 1, 2.5)
    HEAVY = ("heavy", 8, 3.0)

    def __init__(self, label, weight, pick_time):
        self.label = label
        self.weight = weight
        self.pick_time = pick_time


@dataclass
class Position:
    x: float
    y: float
    z: float = 0

    def distance_to(self, other: 'Position') -> float:
        return math.sqrt((self.x - other.x)**2 + (self.y - other.y)**2)

    def __eq__(self, other):
        if not isinstance(other, Position):
            return False
        return self.x == other.x and self.y == other.y and self.z == other.z

    def __hash__(self):
        return hash((self.x, self.y, self.z))

    def to_tuple(self):
        return (self.x, self.y, self.z)


@dataclass
class Item:
    id: int
    item_type: ItemType
    storage_position: Optional[Position] = None


@dataclass
class StorageSlot:
    position: Position
    row: int
    col: int
    level: int
    item: Optional[Item] = None
    reserved: bool = False
    nearest_aisle_x: float = 0.0  # X pozice nejbližší uličky

    @property
    def is_empty(self):
        return self.item is None and not self.reserved


@dataclass
class Order:
    id: int
    items: list
    priority: OrderPriority
    created_at: float
    completed_at: Optional[float] = None
    picked_items: list = field(default_factory=list)

    @property
    def is_complete(self):
        return len(self.picked_items) == len(self.items)


class AGV:
    """Automatický řízený vozík"""

    def __init__(self, env: simpy.Environment, agv_id: int, warehouse: 'Warehouse',
                 config: Optional[Config] = None):
        self.env = env
        self.id = agv_id
        self.warehouse = warehouse

        # Pozice a stav
        self.position = Position(0, 0, 0)
        self.state = AGVState.IDLE
        self.target_position: Optional[Position] = None
        self.current_path: list = []

        # Pro real-time interpolaci pohybu
        self.move_start_pos: Optional[Position] = None
        self.move_end_pos: Optional[Position] = None
        self.move_start_time: float = 0
        self.move_end_time: float = 0

        # Zámek pro exkluzivní přístup k AGV
        self.busy = False

        # Náklad
        self.carried_item: Optional[Item] = None
        self.max_capacity = 1

        # Načti parametry z konfigurace nebo použij výchozí hodnoty
        agv_config = config.agv if config else None

        # Baterie
        self.battery_level = 100.0
        self.battery_drain_per_meter = agv_config.battery_drain_per_meter if agv_config else 0.05
        self.battery_drain_per_pick = agv_config.battery_drain_per_pick if agv_config else 1.0
        self.low_battery_threshold = agv_config.low_battery_threshold if agv_config else 25.0
        self.critical_battery_threshold = agv_config.critical_battery_threshold if agv_config else 15.0
        self.charge_rate = agv_config.charge_rate if agv_config else 2.0

        # Rychlost a výkon
        self.speed = agv_config.speed if agv_config else 3.0
        self.pick_time_multiplier = 1.0

        # Statistiky
        self.total_distance = 0.0
        self.total_picks = 0
        self.total_drops = 0
        self.breakdown_count = 0

        # Spolehlivost
        self.breakdown_probability = agv_config.breakdown_probability if agv_config else 0.0002
        self.repair_time_range = (
            (agv_config.repair_time_min, agv_config.repair_time_max)
            if agv_config else (15, 45)
        )

        # Event callbacks
        self.on_state_change: Optional[Callable] = None
        self.on_position_change: Optional[Callable] = None

    def _notify_state_change(self):
        if self.on_state_change:
            self.on_state_change(self)

    def _notify_position_change(self):
        if self.on_position_change:
            self.on_position_change(self)

    def get_interpolated_position(self, current_time: float) -> Position:
        """Vrátí interpolovanou pozici AGV pro daný čas simulace"""
        if self.move_start_pos is None or self.move_end_pos is None:
            return self.position

        # Vypočti progress (0.0 až 1.0)
        total_time = self.move_end_time - self.move_start_time
        if total_time <= 0:
            return self.position

        elapsed = current_time - self.move_start_time
        progress = max(0.0, min(1.0, elapsed / total_time))

        # Lineární interpolace
        x = self.move_start_pos.x + (self.move_end_pos.x - self.move_start_pos.x) * progress
        y = self.move_start_pos.y + (self.move_end_pos.y - self.move_start_pos.y) * progress
        z = self.move_start_pos.z + (self.move_end_pos.z - self.move_start_pos.z) * progress

        return Position(x, y, z)

    def move_to(self, target: Position):
        """Přesun AGV na cílovou pozici pomocí A* pathfinding"""
        self.state = AGVState.MOVING
        self.target_position = target
        self._notify_state_change()

        # Najdi cestu
        path = self.warehouse.find_path(self.position, target)
        self.current_path = path

        for next_pos in path:
            distance = self.position.distance_to(next_pos)
            travel_time = distance / self.speed

            # Nastav interpolační data pro real-time vizualizaci
            self.move_start_pos = Position(self.position.x, self.position.y, self.position.z)
            self.move_end_pos = next_pos
            self.move_start_time = self.env.now
            self.move_end_time = self.env.now + travel_time

            yield self.env.timeout(travel_time)

            # Aktualizuj pozici na konci segmentu
            self.position = next_pos
            self.move_start_pos = None
            self.move_end_pos = None
            self.total_distance += distance
            self.battery_level -= distance * self.battery_drain_per_meter
            self._notify_position_change()

            # Kontrola poruchy
            if random.random() < self.breakdown_probability * distance:
                yield from self._handle_breakdown()

            # Kontrola baterie - ale ne během emergency charge (prevence rekurze)
            if self.battery_level <= self.critical_battery_threshold and not getattr(self, '_in_emergency_charge', False):
                yield from self._emergency_charge()

        self.target_position = None
        self.current_path = []
        self.state = AGVState.IDLE
        self._notify_state_change()

    def pick_item(self, slot: StorageSlot):
        """Vyzvednutí položky z regálu"""
        if self.carried_item is not None:
            raise ValueError("AGV již nese položku")

        self.state = AGVState.PICKING
        self._notify_state_change()

        # Čas pickingu závisí na typu položky a výšce
        base_time = slot.item.item_type.pick_time
        height_factor = 1 + (slot.level * 0.3)
        pick_time = base_time * height_factor * self.pick_time_multiplier

        yield self.env.timeout(pick_time)

        self.carried_item = slot.item
        slot.item = None
        slot.reserved = False
        self.battery_level -= self.battery_drain_per_pick
        self.total_picks += 1

        self.state = AGVState.IDLE
        self._notify_state_change()

    def drop_item(self, slot: StorageSlot):
        """Uložení položky do regálu"""
        if self.carried_item is None:
            raise ValueError("AGV nenese žádnou položku")

        self.state = AGVState.DROPPING
        self._notify_state_change()

        # Čas uložení
        drop_time = 1.0 + (slot.level * 0.2)
        yield self.env.timeout(drop_time)

        self.carried_item.storage_position = slot.position
        slot.item = self.carried_item
        slot.reserved = False
        self.carried_item = None
        self.total_drops += 1

        self.state = AGVState.IDLE
        self._notify_state_change()

    def drop_item_at_station(self):
        """Položení předmětu na stanici (picking/expedice)"""
        if self.carried_item is None:
            raise ValueError("AGV nenese žádnou položku")

        self.state = AGVState.DROPPING
        self._notify_state_change()

        yield self.env.timeout(0.5)

        item = self.carried_item
        self.carried_item = None
        self.total_drops += 1

        self.state = AGVState.IDLE
        self._notify_state_change()

        return item

    def charge(self):
        """Nabíjení baterie na nabíjecí stanici"""
        self.state = AGVState.CHARGING
        self._notify_state_change()

        while self.battery_level < 100.0:
            yield self.env.timeout(1)
            self.battery_level = min(100.0, self.battery_level + self.charge_rate)
            self._notify_position_change()  # Update pro vizualizaci

        self.state = AGVState.IDLE
        self._notify_state_change()

    def _handle_breakdown(self):
        """Zpracování poruchy"""
        self.state = AGVState.BROKEN
        self.breakdown_count += 1
        self._notify_state_change()

        repair_time = random.uniform(*self.repair_time_range)

        # Přivolání technika
        with self.warehouse.maintenance_crew.request() as req:
            yield req
            self.state = AGVState.MAINTENANCE
            self._notify_state_change()
            yield self.env.timeout(repair_time)

        self.state = AGVState.IDLE
        self._notify_state_change()

    def _emergency_charge(self):
        """Nouzové nabíjení při kritické baterii"""
        self._in_emergency_charge = True
        charging_station = self.warehouse.get_nearest_charging_station(self.position)
        yield from self.move_to(charging_station)
        yield from self.charge()
        self._in_emergency_charge = False

    @property
    def needs_charging(self):
        return self.battery_level <= self.low_battery_threshold


class Warehouse:
    """Model automatizovaného skladu"""

    def __init__(self, env: simpy.Environment, config: Union[Config, dict] = None):
        self.env = env

        # Podpora pro Config objekt i starý dict formát
        if isinstance(config, Config):
            self.config = config
            self.rows = config.warehouse.rows
            self.cols = config.warehouse.cols
            self.levels = config.warehouse.levels
            self.num_agvs = config.agv.num_agvs
            self.num_charging_stations = config.stations.num_charging_stations
            self.num_picking_stations = config.stations.num_picking_stations
        else:
            # Zpětná kompatibilita se starým dict formátem
            self.config = None
            config = config or {}
            self.rows = config.get('rows', 10)
            self.cols = config.get('cols', 20)
            self.levels = config.get('levels', 3)
            self.num_agvs = config.get('num_agvs', 5)
            self.num_charging_stations = config.get('num_charging_stations', 2)
            self.num_picking_stations = config.get('num_picking_stations', 2)

        # Rozměry
        self.slot_width = 2.0  # metry - šířka regálu
        self.slot_depth = 1.5  # hloubka regálu
        self.aisle_width = 4.0  # šířka uličky mezi regály (pro AGV)
        self.main_aisle_width = 5.0  # hlavní ulička na spodku

        # Regály jsou v párech, mezi každým párem je ulička
        # Struktura: [regál][regál][ulička][regál][regál][ulička]...
        self.slots_per_block = 2  # 2 regály vedle sebe, pak ulička

        # Výpočet celkových rozměrů
        num_blocks = (self.cols + self.slots_per_block - 1) // self.slots_per_block
        self.width = self.cols * self.slot_width + num_blocks * self.aisle_width
        self.depth = self.rows * self.slot_depth + 15  # + prostor pro stanice

        # Seznam pozic uliček (x souřadnice)
        self.aisle_x_positions = []

        # Inicializace komponent
        self.storage_slots: list[StorageSlot] = []
        self.agvs: list[AGV] = []
        self.orders: list[Order] = []
        self.completed_orders: list[Order] = []

        # Pozice stanic (budou nastaveny v _init_stations)
        self.receiving_station = None
        self.picking_stations = []
        self.expedition_station = None
        self.charging_stations = []

        # SimPy resources - vysoká kapacita pro paralelní práci
        if self.config:
            maintenance_capacity = self.config.stations.maintenance_crew_size
            receiving_capacity = self.config.stations.receiving_dock_capacity
            expedition_capacity = self.config.stations.expedition_dock_capacity
        else:
            maintenance_capacity = 3
            receiving_capacity = max(4, self.num_agvs // 2)
            expedition_capacity = max(4, self.num_agvs // 2)

        self.maintenance_crew = simpy.Resource(env, capacity=maintenance_capacity)
        self.receiving_dock = simpy.Resource(env, capacity=receiving_capacity)
        self.expedition_dock = simpy.Resource(env, capacity=expedition_capacity)

        # Generátory ID
        self._item_id_counter = 0
        self._order_id_counter = 0

        # Statistiky
        self.stats = {
            'items_received': 0,
            'items_shipped': 0,
            'orders_completed': 0,
            'total_order_time': 0,
            'agv_breakdowns': 0
        }

        # Event callbacks pro vizualizaci
        self.on_item_stored: Optional[Callable] = None
        self.on_item_picked: Optional[Callable] = None
        self.on_order_completed: Optional[Callable] = None

        # Inicializace
        self._init_storage()
        self._init_stations()
        self._init_agvs()
        self._init_pathfinding_grid()

    def _init_storage(self):
        """Inicializace regálového systému s uličkami"""
        # Hlavní ulička na spodku (y = -main_aisle_width/2)
        self.main_aisle_y = -self.main_aisle_width / 2

        # Nejdřív vytvoř seznam pozic uliček
        current_x = 0
        temp_aisles = []
        for col in range(self.cols):
            if col > 0 and col % self.slots_per_block == 0:
                aisle_x = current_x + self.aisle_width / 2
                temp_aisles.append(aisle_x)
                current_x += self.aisle_width
            current_x += self.slot_width

        # Přidej krajní uličky
        self.aisle_x_positions = [-self.aisle_width / 2] + temp_aisles + [current_x + self.aisle_width / 2]
        self.width = current_x

        # Teď vytvoř sloty
        current_x = 0
        for col in range(self.cols):
            # Po každých 2 regálech přidej uličku
            if col > 0 and col % self.slots_per_block == 0:
                current_x += self.aisle_width

            for row in range(self.rows):
                for level in range(self.levels):
                    x = current_x + self.slot_width / 2
                    y = row * self.slot_depth + self.slot_depth / 2
                    z = level * 2.0

                    slot = StorageSlot(
                        position=Position(x, y, z),
                        row=row,
                        col=col,
                        level=level
                    )
                    # Přiřaď nejbližší uličku k tomuto slotu
                    slot.nearest_aisle_x = self._get_nearest_aisle_x(x)
                    self.storage_slots.append(slot)

            current_x += self.slot_width

    def _get_nearest_aisle_x(self, x: float) -> float:
        """Najde nejbližší uličku k dané x pozici"""
        if not self.aisle_x_positions:
            return x
        return min(self.aisle_x_positions, key=lambda ax: abs(ax - x))

    def _init_stations(self):
        """Inicializace stanic v hlavní uličce"""
        # Příjmová stanice - vlevo v hlavní uličce
        self.receiving_station = Position(self.aisle_x_positions[0], self.main_aisle_y, 0)

        # Expediční stanice - vpravo v hlavní uličce
        self.expedition_station = Position(self.aisle_x_positions[-1], self.main_aisle_y, 0)

        # Picking/balící stanice - uprostřed hlavní uličky
        for i in range(self.num_picking_stations):
            if len(self.aisle_x_positions) > 2:
                # Umísti do prostředních uliček
                aisle_idx = 1 + (i * (len(self.aisle_x_positions) - 2)) // max(1, self.num_picking_stations)
                x = self.aisle_x_positions[min(aisle_idx, len(self.aisle_x_positions) - 2)]
            else:
                x = self.width / 2
            self.picking_stations.append(Position(x, self.main_aisle_y - 3, 0))

        # Nabíjecí stanice - v různých uličkách, na horním konci
        for i in range(self.num_charging_stations):
            if len(self.aisle_x_positions) > 2:
                # Rozlož do různých uliček
                aisle_idx = 1 + (i * (len(self.aisle_x_positions) - 2)) // self.num_charging_stations
                x = self.aisle_x_positions[min(aisle_idx, len(self.aisle_x_positions) - 2)]
            else:
                x = self.width / 2 + (i - self.num_charging_stations / 2) * 5
            # Umísti na horní konec uličky
            y = self.rows * self.slot_depth + 3
            self.charging_stations.append(Position(x, y, 0))

    def _init_agvs(self):
        """Inicializace AGV robotů"""
        for i in range(self.num_agvs):
            agv = AGV(self.env, i, self, self.config)
            # Rozmístění AGV v hlavní uličce na startu
            if self.charging_stations:
                # Rozlož mezi nabíjecí stanice
                station_idx = i % len(self.charging_stations)
                agv.position = Position(
                    self.charging_stations[station_idx].x,
                    self.charging_stations[station_idx].y,
                    0
                )
            else:
                # Fallback - v hlavní uličce
                agv.position = Position(
                    self.width / 2 + (i - self.num_agvs / 2) * 2,
                    self.main_aisle_y,
                    0
                )
            self.agvs.append(agv)

    def _init_pathfinding_grid(self):
        """Inicializace mřížky pro pathfinding - pouze uličky jsou průchozí"""
        pass  # Používáme uličkový systém místo mřížky

    def find_path(self, start: Position, end: Position) -> list[Position]:
        """Pathfinding po uličkách - AGV jezdí pouze v uličkách, ne přes regály"""
        path = []

        # Najdi nejbližší uličku ke startu a cíli
        start_aisle_x = self._get_nearest_aisle_x(start.x)
        end_aisle_x = self._get_nearest_aisle_x(end.x)

        # 1. Pokud nejsme v uličce, přesuň se do nejbližší uličky (bokem k regálu)
        if abs(start.x - start_aisle_x) > 0.1:
            path.append(Position(start_aisle_x, start.y, 0))

        # 2. Jeď po uličce dolů do hlavní uličky
        current_x = start_aisle_x
        if start.y > self.main_aisle_y + 0.1:
            path.append(Position(current_x, self.main_aisle_y, 0))

        # 3. Jeď po hlavní uličce do cílové uličky
        if abs(current_x - end_aisle_x) > 0.1:
            path.append(Position(end_aisle_x, self.main_aisle_y, 0))

        # 4. Jeď nahoru cílovou uličkou k cíli
        if end.y > self.main_aisle_y + 0.1:
            path.append(Position(end_aisle_x, end.y, 0))

        # 5. Přesuň se k regálu (bokem z uličky)
        if abs(end.x - end_aisle_x) > 0.1:
            path.append(Position(end.x, end.y, 0))

        # Pokud je cíl přímo v hlavní uličce nebo pod ní
        if end.y <= self.main_aisle_y:
            path = []
            if abs(start.x - start_aisle_x) > 0.1:
                path.append(Position(start_aisle_x, start.y, 0))
            if start.y > self.main_aisle_y + 0.1:
                path.append(Position(start_aisle_x, self.main_aisle_y, 0))
            if abs(start_aisle_x - end.x) > 0.1:
                path.append(Position(end.x, self.main_aisle_y, 0))
            if end.y < self.main_aisle_y - 0.1:
                path.append(Position(end.x, end.y, 0))

        # Finální pozice pokud ještě není v cestě
        if not path or (path[-1].x != end.x or path[-1].y != end.y):
            path.append(Position(end.x, end.y, 0))

        # Odstraň duplikáty a zbytečné body
        cleaned_path = []
        for p in path:
            if not cleaned_path or (abs(p.x - cleaned_path[-1].x) > 0.1 or abs(p.y - cleaned_path[-1].y) > 0.1):
                cleaned_path.append(p)

        return cleaned_path

    def get_nearest_charging_station(self, pos: Position) -> Position:
        """Najde nejbližší nabíjecí stanici"""
        return min(self.charging_stations, key=lambda s: pos.distance_to(s))

    def get_empty_slot(self, item_type: ItemType = None) -> Optional[StorageSlot]:
        """Najde prázdný slot pro uskladnění - náhodně rozloženo po celém skladu"""
        empty_slots = [s for s in self.storage_slots if s.is_empty]

        if not empty_slots:
            return None

        # Preference: nižší patra pro těžké, vyšší pro lehké
        if item_type:
            if item_type in [ItemType.HEAVY, ItemType.LARGE]:
                # Těžké na spodní patra, ale náhodně v rámci řad
                empty_slots = [s for s in empty_slots if s.level <= 1] or empty_slots
            elif item_type == ItemType.FRAGILE:
                # Křehké taky dole
                empty_slots = [s for s in empty_slots if s.level <= 1] or empty_slots
            else:
                # Lehké nahoru
                empty_slots = [s for s in empty_slots if s.level >= 1] or empty_slots

        # Náhodný výběr z vhodných slotů - aby se položky rozložily po celém skladu
        slot = random.choice(empty_slots)
        slot.reserved = True
        return slot

    def get_idle_agv(self, for_picking: bool = False) -> Optional[AGV]:
        """Najde volné AGV a zamkne ho

        for_picking: True pokud je AGV pro vychystávání objednávek (má prioritu)
        """
        idle_agvs = [a for a in self.agvs
                     if a.state == AGVState.IDLE and not a.busy and not a.needs_charging]

        if not idle_agvs:
            # Zkus najít AGV co nepotřebuje nutně nabíjet
            idle_agvs = [a for a in self.agvs
                         if a.state == AGVState.IDLE and not a.busy]

        if not idle_agvs:
            return None

        # Pro vychystávání preferuj AGV s vyšší baterií
        if for_picking:
            idle_agvs.sort(key=lambda a: -a.battery_level)

        agv = idle_agvs[0] if for_picking else random.choice(idle_agvs)
        agv.busy = True  # Zamkni AGV
        return agv

    def create_item(self, item_type: ItemType = None) -> Item:
        """Vytvoří novou položku"""
        if item_type is None:
            item_type = random.choice(list(ItemType))

        self._item_id_counter += 1
        return Item(id=self._item_id_counter, item_type=item_type)

    def create_order(self, num_items: int = None, priority: OrderPriority = None) -> Order:
        """Vytvoří novou objednávku"""
        # Načti konfiguraci objednávek
        if self.config:
            min_items = self.config.orders.min_items
            max_items = self.config.orders.max_items
            priority_weights = self.config.orders.priority_weights
        else:
            min_items = 1
            max_items = 5
            priority_weights = [0.1, 0.6, 0.25, 0.05]

        if num_items is None:
            num_items = random.randint(min_items, max_items)
        if priority is None:
            priority = random.choices(list(OrderPriority), weights=priority_weights)[0]

        # Vyber náhodné položky ze skladu
        stored_items = [s.item for s in self.storage_slots if s.item is not None]

        if len(stored_items) < num_items:
            num_items = len(stored_items)

        if num_items == 0:
            return None

        items = random.sample(stored_items, num_items)

        self._order_id_counter += 1
        order = Order(
            id=self._order_id_counter,
            items=items,
            priority=priority,
            created_at=self.env.now
        )
        self.orders.append(order)

        return order

    # === PROCESY ===

    def receiving_process(self):
        """Proces příjmu zboží - spouští paralelní úlohy pro každou položku"""
        # Načti konfiguraci příjmu
        if self.config:
            interval = self.config.receiving.interval
            batch_min = self.config.receiving.batch_min
            batch_max = self.config.receiving.batch_max
            max_util = self.config.receiving.max_utilization
        else:
            interval = 2.0
            batch_min = 3
            batch_max = 8
            max_util = 0.8

        while True:
            # Krátký interval mezi dávkami
            yield self.env.timeout(random.expovariate(1/interval))

            # Kontrola - nepřijímej když je sklad skoro plný
            utilization = sum(1 for s in self.storage_slots if s.item) / len(self.storage_slots)
            if utilization > max_util:
                yield self.env.timeout(5)
                continue

            # Dávka zboží přijede
            batch_size = random.randint(batch_min, batch_max)

            # Spusť paralelní procesy pro každou položku v dávce
            for _ in range(batch_size):
                item = self.create_item()
                self.env.process(self._store_single_item(item))

    def _store_single_item(self, item: Item):
        """Proces uskladnění jedné položky - běží paralelně"""
        # Najdi volný slot
        slot = self.get_empty_slot(item.item_type)
        if slot is None:
            return  # Sklad plný

        # Počkej na volné AGV (max 60s, pak vzdej)
        agv = None
        wait_time = 0
        while agv is None and wait_time < 60:
            agv = self.get_idle_agv(for_picking=False)
            if agv is None:
                yield self.env.timeout(1)
                wait_time += 1

        if agv is None:
            slot.reserved = False  # Uvolni slot
            return

        # AGV jede pro položku na příjem
        yield from agv.move_to(self.receiving_station)

        # Naložení
        agv.carried_item = item
        yield self.env.timeout(0.5)

        # AGV jede do regálu
        slot_floor_pos = Position(slot.position.x, slot.position.y, 0)
        yield from agv.move_to(slot_floor_pos)

        # Uložení
        yield from agv.drop_item(slot)

        # Uvolni AGV
        agv.busy = False

        self.stats['items_received'] += 1

        if self.on_item_stored:
            self.on_item_stored(item, slot)

    def order_generation_process(self):
        """Proces generování objednávek"""
        # Načti konfiguraci objednávek
        if self.config:
            start_delay = self.config.orders.start_delay
            min_stock = self.config.orders.min_stock_for_orders
            base_interval = self.config.orders.base_interval
        else:
            start_delay = 30.0
            min_stock = 10
            base_interval = 15.0

        # Počkej na naskladnění něčeho
        yield self.env.timeout(start_delay)

        while True:
            # Interval závisí na počtu položek na skladě
            stored_count = sum(1 for s in self.storage_slots if s.item is not None)

            if stored_count < min_stock:
                # Málo zboží - čekej déle
                yield self.env.timeout(5)
                continue

            # Rychlost objednávek závisí na zaplnění skladu
            adaptive_interval = max(3, base_interval - stored_count // 20)
            yield self.env.timeout(random.expovariate(1/adaptive_interval))

            # Generuj 1-2 objednávky
            num_orders = random.randint(1, 2)
            for _ in range(num_orders):
                order = self.create_order()
                if order:
                    self.env.process(self.order_fulfillment_process(order))

    def order_fulfillment_process(self, order: Order):
        """Proces zpracování objednávky"""
        picking_station = random.choice(self.picking_stations)

        for item in order.items:
            # Najdi slot s položkou
            slot = next((s for s in self.storage_slots if s.item and s.item.id == item.id), None)

            if slot is None:
                continue  # Položka už není

            # Rezervuj slot
            slot.reserved = True

            # Najdi AGV - objednávky mají prioritu
            agv = None
            while agv is None:
                agv = self.get_idle_agv(for_picking=True)
                if agv is None:
                    yield self.env.timeout(0.5)

            # AGV jede do regálu
            slot_floor_pos = Position(slot.position.x, slot.position.y, 0)
            yield from agv.move_to(slot_floor_pos)

            # Ověř že položka stále existuje (race condition prevention)
            if slot.item is None:
                slot.reserved = False
                agv.busy = False  # Uvolni AGV
                continue

            # Vyzvednutí
            yield from agv.pick_item(slot)

            if self.on_item_picked:
                self.on_item_picked(item, slot)

            # AGV jede na picking stanici (balení)
            yield from agv.move_to(picking_station)

            # Balení na picking stanici
            yield self.env.timeout(2)  # Čas na zabalení

            # AGV jede do EXPEDICE (červená budova)
            yield from agv.move_to(self.expedition_station)

            # Položení v expedici
            if agv.carried_item is not None:
                picked_item = yield from agv.drop_item_at_station()
                order.picked_items.append(picked_item)

            # Uvolni AGV pro další úkoly
            agv.busy = False

        # Objednávka dokončena
        if order.is_complete:
            order.completed_at = self.env.now
            self.orders.remove(order)
            self.completed_orders.append(order)

            self.stats['orders_completed'] += 1
            self.stats['total_order_time'] += (order.completed_at - order.created_at)
            self.stats['items_shipped'] += len(order.items)

            if self.on_order_completed:
                self.on_order_completed(order)

    def agv_charging_process(self):
        """Proces nabíjení AGV"""
        while True:
            yield self.env.timeout(5)  # Kontrola každých 5s

            for agv in self.agvs:
                if agv.state == AGVState.IDLE and not agv.busy and agv.needs_charging:
                    agv.busy = True
                    self.env.process(self._charge_agv(agv))

    def _charge_agv(self, agv: AGV):
        """Pomocný proces pro nabíjení jednoho AGV"""
        station = self.get_nearest_charging_station(agv.position)
        yield from agv.move_to(station)
        yield from agv.charge()
        agv.busy = False

    def run(self):
        """Spuštění všech procesů skladu"""
        self.env.process(self.receiving_process())
        self.env.process(self.order_generation_process())
        self.env.process(self.agv_charging_process())

    def get_statistics(self) -> dict:
        """Vrátí aktuální statistiky"""
        occupied_slots = sum(1 for s in self.storage_slots if s.item is not None)
        total_slots = len(self.storage_slots)

        avg_order_time = 0
        if self.stats['orders_completed'] > 0:
            avg_order_time = self.stats['total_order_time'] / self.stats['orders_completed']

        return {
            'time': self.env.now,
            'items_received': self.stats['items_received'],
            'items_shipped': self.stats['items_shipped'],
            'orders_completed': self.stats['orders_completed'],
            'orders_pending': len(self.orders),
            'avg_order_time': avg_order_time,
            'storage_utilization': occupied_slots / total_slots * 100,
            'agv_states': {state.value: sum(1 for a in self.agvs if a.state == state)
                         for state in AGVState},
            'total_breakdowns': sum(a.breakdown_count for a in self.agvs)
        }


# === TEST ===
if __name__ == "__main__":
    from config import get_config

    print("=== Test simulace skladu ===\n")

    # Použij konfigurační systém
    config = get_config('default')
    config.print_summary()

    env = simpy.Environment()
    warehouse = Warehouse(env, config)
    warehouse.run()

    # Simulace na 1 hodinu (3600 sekund)
    duration = config.simulation.headless_duration
    print(f"\nSpouštím simulaci na {duration // 60} minut...")

    for t in range(0, duration + 1, 600):  # každých 10 minut
        env.run(until=t)
        stats = warehouse.get_statistics()
        print(f"\nČas: {t//60} min")
        print(f"  Přijato položek: {stats['items_received']}")
        print(f"  Expedováno položek: {stats['items_shipped']}")
        print(f"  Dokončených objednávek: {stats['orders_completed']}")
        print(f"  Čekajících objednávek: {stats['orders_pending']}")
        print(f"  Využití skladu: {stats['storage_utilization']:.1f}%")
        print(f"  Stavy AGV: {stats['agv_states']}")

    print("\n=== Simulace dokončena ===")
