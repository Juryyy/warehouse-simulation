"""
Optimizer - Automatické hledání optimální konfigurace skladu
============================================================

Spuštění:
    python optimizer.py              # Základní optimalizace
    python optimizer.py --thorough   # Důkladnější (více kombinací)
    python optimizer.py --quick      # Rychlý test (méně kombinací)
"""

import simpy
import itertools
from dataclasses import dataclass
from typing import List, Tuple
import time

from warehouse_model import Warehouse
from config import (
    Config, WarehouseConfig, AGVConfig, StationConfig,
    ReceivingConfig, OrderConfig, SimulationConfig,
    ROWS, COLS, LEVELS, RECEIVING_INTERVAL, ORDER_INTERVAL
)


@dataclass
class SimulationResult:
    """Výsledek jedné simulace"""
    config_name: str
    num_agvs: int
    charging_stations: int
    picking_stations: int

    # Metriky
    items_received: int
    items_shipped: int
    orders_completed: int
    orders_pending: int
    avg_order_time: float
    storage_utilization: float
    total_breakdowns: int

    # Skóre (vypočítané)
    score: float = 0.0

    def __str__(self):
        return (f"AGV:{self.num_agvs:2d} | Charg:{self.charging_stations} | Pick:{self.picking_stations} | "
                f"Shipped:{self.items_shipped:4d} | Pending:{self.orders_pending:2d} | "
                f"AvgTime:{self.avg_order_time:5.1f}s | Score:{self.score:6.1f}")


def run_simulation(num_agvs: int, charging_stations: int, picking_stations: int,
                   duration: int = 1800, verbose: bool = False) -> SimulationResult:
    """Spustí jednu simulaci a vrátí výsledky"""

    config = Config(
        warehouse=WarehouseConfig(rows=ROWS, cols=COLS, levels=LEVELS),
        agv=AGVConfig(num_agvs=num_agvs),
        stations=StationConfig(
            num_charging_stations=charging_stations,
            num_picking_stations=picking_stations
        ),
        receiving=ReceivingConfig(interval=RECEIVING_INTERVAL),
        orders=OrderConfig(base_interval=ORDER_INTERVAL),
        simulation=SimulationConfig(),
    )

    env = simpy.Environment()
    warehouse = Warehouse(env, config)
    warehouse.run()

    # Spusť simulaci
    env.run(until=duration)

    # Získej statistiky
    stats = warehouse.get_statistics()

    result = SimulationResult(
        config_name=f"AGV{num_agvs}_C{charging_stations}_P{picking_stations}",
        num_agvs=num_agvs,
        charging_stations=charging_stations,
        picking_stations=picking_stations,
        items_received=stats['items_received'],
        items_shipped=stats['items_shipped'],
        orders_completed=stats['orders_completed'],
        orders_pending=stats['orders_pending'],
        avg_order_time=stats['avg_order_time'],
        storage_utilization=stats['storage_utilization'],
        total_breakdowns=stats['total_breakdowns'],
    )

    # Vypočítej skóre
    result.score = calculate_score(result, num_agvs, charging_stations, picking_stations)

    return result


def calculate_score(result: SimulationResult, num_agvs: int,
                    charging_stations: int, picking_stations: int) -> float:
    """
    Vypočítá skóre konfigurace (vyšší = lepší)

    Faktory:
    - Expedované položky (více = lépe)
    - Čekající objednávky (méně = lépe) - PENALIZACE
    - Průměrný čas objednávky (méně = lépe)
    - Náklady na infrastrukturu (méně = lépe)
    """

    # Základní skóre = expedované položky
    score = result.items_shipped * 10

    # Bonus za dokončené objednávky
    score += result.orders_completed * 20

    # VELKÁ penalizace za čekající objednávky (fronta)
    score -= result.orders_pending * 50

    # Penalizace za dlouhý čas objednávky
    if result.avg_order_time > 0:
        score -= result.avg_order_time * 2

    # Náklady na infrastrukturu (odhadované)
    # AGV robot = 100 bodů, nabíjecí stanice = 30, picking = 50
    infrastructure_cost = num_agvs * 100 + charging_stations * 30 + picking_stations * 50
    score -= infrastructure_cost * 0.5

    # Penalizace za poruchy
    score -= result.total_breakdowns * 10

    return score


def optimize(agv_range: Tuple[int, int] = (2, 10),
             charging_range: Tuple[int, int] = (1, 4),
             picking_range: Tuple[int, int] = (1, 5),
             duration: int = 1800,
             verbose: bool = True) -> List[SimulationResult]:
    """
    Projde různé konfigurace a najde optimální

    Args:
        agv_range: (min, max) počet AGV robotů
        charging_range: (min, max) nabíjecí stanice
        picking_range: (min, max) picking stanice
        duration: délka každé simulace (sekundy)
        verbose: vypisovat průběh
    """

    results = []

    # Všechny kombinace
    agv_values = range(agv_range[0], agv_range[1] + 1)
    charging_values = range(charging_range[0], charging_range[1] + 1)
    picking_values = range(picking_range[0], picking_range[1] + 1)

    combinations = list(itertools.product(agv_values, charging_values, picking_values))
    total = len(combinations)

    print(f"\n{'='*60}")
    print(f"  OPTIMALIZACE KONFIGURACE SKLADU")
    print(f"{'='*60}")
    print(f"\nSklad: {ROWS}×{COLS}×{LEVELS} = {ROWS*COLS*LEVELS} slotů")
    print(f"Příjem: interval {RECEIVING_INTERVAL}s")
    print(f"Objednávky: interval {ORDER_INTERVAL}s")
    print(f"\nTestuji {total} kombinací ({duration}s každá)...")
    print(f"AGV: {agv_range[0]}-{agv_range[1]}, Charging: {charging_range[0]}-{charging_range[1]}, Picking: {picking_range[0]}-{picking_range[1]}")
    print(f"\n{'-'*60}")

    start_time = time.time()

    for i, (num_agvs, charging, picking) in enumerate(combinations, 1):
        if verbose:
            print(f"[{i:3d}/{total}] AGV={num_agvs}, Charging={charging}, Picking={picking}...", end=" ")

        result = run_simulation(num_agvs, charging, picking, duration)
        results.append(result)

        if verbose:
            print(f"Score: {result.score:6.1f} | Pending: {result.orders_pending}")

    elapsed = time.time() - start_time

    # Seřaď podle skóre
    results.sort(key=lambda r: r.score, reverse=True)

    print(f"\n{'='*60}")
    print(f"  VÝSLEDKY (seřazeno podle skóre)")
    print(f"{'='*60}")
    print(f"\nČas optimalizace: {elapsed:.1f}s")
    print()

    # Top 10
    print("TOP 10 KONFIGURACE:")
    print("-" * 80)
    for i, r in enumerate(results[:10], 1):
        status = "[OK]" if r.orders_pending <= 2 else "[FRONTA]"
        print(f"{i:2d}. {r} | {status}")

    # Nejhorší 3
    print(f"\n{'NEJHORŠÍ 3 KONFIGURACE:'}")
    print("-" * 80)
    for r in results[-3:]:
        print(f"    {r}")

    # Optimální konfigurace
    best = results[0]
    print(f"\n{'='*60}")
    print(f"  OPTIMÁLNÍ KONFIGURACE")
    print(f"{'='*60}")
    print(f"\n  AGV robotů:        {best.num_agvs}")
    print(f"  Nabíjecí stanice:  {best.charging_stations}")
    print(f"  Picking stanice:   {best.picking_stations}")
    print(f"\n  Expedováno:        {best.items_shipped} položek")
    print(f"  Dokončeno:         {best.orders_completed} objednávek")
    print(f"  Čekajících:        {best.orders_pending}")
    print(f"  Prům. čas obj.:    {best.avg_order_time:.1f}s")
    print(f"  Skóre:             {best.score:.1f}")

    # Doporučení
    print(f"\n{'='*60}")
    print(f"  DOPORUČENÍ PRO config.py")
    print(f"{'='*60}")
    print(f"""
# Optimální konfigurace (nalezeno optimizerem)
NUM_AGVS = {best.num_agvs}
CHARGING_STATIONS = {best.charging_stations}
PICKING_STATIONS = {best.picking_stations}
""")

    return results


def quick_optimize():
    """Rychlá optimalizace - méně kombinací"""
    return optimize(
        agv_range=(3, 8),
        charging_range=(1, 3),
        picking_range=(2, 4),
        duration=900,  # 15 minut
    )


def thorough_optimize():
    """Důkladná optimalizace - více kombinací"""
    return optimize(
        agv_range=(2, 15),
        charging_range=(1, 5),
        picking_range=(1, 6),
        duration=3600,  # 1 hodina
    )


def analyze_bottleneck(num_agvs: int = 5, charging: int = 2, picking: int = 2):
    """Analyzuje kde je úzké hrdlo pro danou konfiguraci"""

    print(f"\n{'='*60}")
    print(f"  ANALÝZA ÚZKÝCH HRDEL")
    print(f"{'='*60}")
    print(f"\nKonfigurace: AGV={num_agvs}, Charging={charging}, Picking={picking}")
    print()

    # Testuj různé varianty
    base = run_simulation(num_agvs, charging, picking, 1200)
    more_agv = run_simulation(num_agvs + 3, charging, picking, 1200)
    more_charging = run_simulation(num_agvs, charging + 2, picking, 1200)
    more_picking = run_simulation(num_agvs, charging, picking + 2, 1200)

    print(f"Baseline:           Pending={base.orders_pending:2d}, Shipped={base.items_shipped:4d}")
    print(f"+3 AGV:             Pending={more_agv.orders_pending:2d}, Shipped={more_agv.items_shipped:4d} ", end="")
    print(f"({'POMAHA' if more_agv.orders_pending < base.orders_pending else 'nepomaha'})")

    print(f"+2 Charging:        Pending={more_charging.orders_pending:2d}, Shipped={more_charging.items_shipped:4d} ", end="")
    print(f"({'POMAHA' if more_charging.orders_pending < base.orders_pending else 'nepomaha'})")

    print(f"+2 Picking:         Pending={more_picking.orders_pending:2d}, Shipped={more_picking.items_shipped:4d} ", end="")
    print(f"({'POMAHA' if more_picking.orders_pending < base.orders_pending else 'nepomaha'})")

    # Určení bottlenecku
    improvements = [
        ("AGV robotů", base.orders_pending - more_agv.orders_pending),
        ("Nabíjecích stanic", base.orders_pending - more_charging.orders_pending),
        ("Picking stanic", base.orders_pending - more_picking.orders_pending),
    ]
    improvements.sort(key=lambda x: x[1], reverse=True)

    print(f"\n>>> Hlavní úzké hrdlo: {improvements[0][0]}")
    if improvements[0][1] <= 0:
        print("    (Systém je dobře vyvážený nebo má jiný problém)")


if __name__ == "__main__":
    import sys

    if "--thorough" in sys.argv:
        thorough_optimize()
    elif "--quick" in sys.argv:
        quick_optimize()
    elif "--analyze" in sys.argv:
        # Analyzuj aktuální konfiguraci z config.py
        from config import NUM_AGVS, CHARGING_STATIONS, PICKING_STATIONS
        analyze_bottleneck(NUM_AGVS, CHARGING_STATIONS, PICKING_STATIONS)
    else:
        # Standardní optimalizace
        optimize()
