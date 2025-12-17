"""
Automatizovaný sklad - Simulace
================================

Spuštění:
    python main.py              # Interaktivní menu
    python main.py --quick      # Rychlý start s výchozí konfigurací
    python main.py --headless   # Bez vizualizace
"""

import argparse
import sys
import simpy

from warehouse_model import Warehouse
from config import Config, get_config, list_templates, TEMPLATES


def interactive_menu() -> Config:
    """Interaktivní menu pro nastavení simulace"""
    print()
    print("=" * 50)
    print("   SIMULACE AUTOMATIZOVANÉHO SKLADU")
    print("=" * 50)
    print()
    print("Vyberte možnost:")
    print()
    print("  [1] Moje konfigurace (z config.py)")
    print("  [2] Malý sklad (testování)")
    print("  [3] Velký sklad")
    print("  [4] Stresový test (přetížení)")
    print("  [5] Vysoký průtok")
    print("  [6] Vlastní nastavení")
    print()

    choice = input("Volba [1-6]: ").strip()

    template_map = {
        '2': 'small',
        '3': 'large',
        '4': 'stress_test',
        '5': 'high_throughput',
    }

    if choice == '1':
        # Použij hodnoty z config.py (globální proměnné nahoře)
        config = get_config()  # bez parametru = načte z config.py
        print("\n>>> Použita konfigurace z config.py")
    elif choice in template_map:
        config = get_config(template_map[choice])
        print(f"\n>>> Použita šablona: {TEMPLATES[template_map[choice]]['name']}")
    elif choice == '6':
        config = custom_config()
    else:
        print("\n>>> Použita výchozí konfigurace")
        config = get_config('default')

    return config


def custom_config() -> Config:
    """Vlastní nastavení parametrů"""
    print()
    print("-" * 50)
    print("VLASTNÍ NASTAVENÍ (Enter = výchozí hodnota)")
    print("-" * 50)

    def get_int(prompt: str, default: int) -> int:
        val = input(f"  {prompt} [{default}]: ").strip()
        return int(val) if val else default

    def get_float(prompt: str, default: float) -> float:
        val = input(f"  {prompt} [{default}]: ").strip()
        return float(val) if val else default

    print("\nSKLAD:")
    rows = get_int("Řady regálů", 8)
    cols = get_int("Sloupce regálů", 16)
    levels = get_int("Patra", 3)

    print("\nAGV ROBOTY:")
    num_agvs = get_int("Počet robotů", 5)
    speed = get_float("Rychlost (m/s)", 3.0)

    print("\nSTANICE:")
    charging = get_int("Nabíjecí stanice", 2)
    picking = get_int("Balicí stanice", 2)

    print("\nPROVOZ:")
    recv_interval = get_float("Interval příjmu zboží (s)", 2.0)
    order_interval = get_float("Interval objednávek (s)", 15.0)

    from config import (
        WarehouseConfig, AGVConfig, StationConfig,
        ReceivingConfig, OrderConfig, SimulationConfig
    )

    return Config(
        warehouse=WarehouseConfig(rows=rows, cols=cols, levels=levels),
        agv=AGVConfig(num_agvs=num_agvs, speed=speed),
        stations=StationConfig(num_charging_stations=charging, num_picking_stations=picking),
        receiving=ReceivingConfig(interval=recv_interval),
        orders=OrderConfig(base_interval=order_interval),
        simulation=SimulationConfig(),
    )


def run_headless(config: Config):
    """Spuštění bez vizualizace"""
    print()
    print("=" * 50)
    print("   SIMULACE (bez vizualizace)")
    print("=" * 50)
    config.print_summary()
    print()

    env = simpy.Environment()
    warehouse = Warehouse(env, config)
    warehouse.run()

    duration = config.simulation.headless_duration
    step = max(1, duration // 10)

    print(f"Simulace: {duration}s ({duration // 60} min)")
    print("-" * 50)

    for t in range(step, duration + 1, step):
        env.run(until=t)
        stats = warehouse.get_statistics()
        print(f"[{t//60:2d}min] Přijato:{stats['items_received']:4d}  "
              f"Expedováno:{stats['items_shipped']:4d}  "
              f"Fronta:{stats['orders_pending']:2d}  "
              f"Sklad:{stats['storage_utilization']:4.1f}%")

    print()
    print("=" * 50)
    print("   VÝSLEDKY")
    print("=" * 50)
    final = warehouse.get_statistics()
    print(f"  Celkem přijato: {final['items_received']}")
    print(f"  Celkem expedováno: {final['items_shipped']}")
    print(f"  Dokončených objednávek: {final['orders_completed']}")
    print(f"  Průměrný čas objednávky: {final['avg_order_time']:.1f}s")
    print(f"  Využití skladu: {final['storage_utilization']:.1f}%")

    print(f"\n  AGV statistiky:")
    for agv in warehouse.agvs:
        print(f"    #{agv.id}: {agv.total_distance:.0f}m, {agv.total_picks} picků, "
              f"{agv.breakdown_count} poruch")


def run_with_visualization(config: Config):
    """Spuštění s vizualizací"""
    from visualization import WarehouseVisualization

    print()
    print("=" * 50)
    print("   SIMULACE (3D vizualizace)")
    print("=" * 50)
    config.print_summary()
    print()
    print("Ovládání:")
    print("  Myš+LMB: Rotace  |  Kolečko: Zoom  |  WASD: Posun")
    print("  Space: Pauza     |  +/-: Rychlost  |  ESC: Konec")
    print()

    env = simpy.Environment()
    warehouse = Warehouse(env, config)
    warehouse.run()

    app = WarehouseVisualization(warehouse, simulation_speed=config.simulation.visualization_speed)
    app.run()


def main():
    parser = argparse.ArgumentParser(description="Simulace automatizovaného skladu")
    parser.add_argument("--quick", "-q", action="store_true", help="Rychlý start")
    parser.add_argument("--headless", action="store_true", help="Bez vizualizace")
    parser.add_argument("--template", "-t", type=str, help="Použít šablonu")
    parser.add_argument("--agvs", type=int, help="Počet AGV")
    parser.add_argument("--rows", type=int, help="Počet řad")
    parser.add_argument("--cols", type=int, help="Počet sloupců")

    args = parser.parse_args()

    # Získej konfiguraci
    if args.quick:
        config = get_config('default')
    elif args.template:
        config = get_config(args.template)
    else:
        config = interactive_menu()

    # Přepiš parametry z příkazové řádky
    if args.agvs:
        config.agv.num_agvs = args.agvs
    if args.rows:
        config.warehouse.rows = args.rows
    if args.cols:
        config.warehouse.cols = args.cols

    # Spusť
    if args.headless:
        run_headless(config)
    else:
        run_with_visualization(config)


if __name__ == "__main__":
    main()
