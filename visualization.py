"""
3D Vizualizace automatizovaného skladu v Panda3D
================================================
Vylepšená verze s trasami AGV a přehlednějším UI
"""

from direct.showbase.ShowBase import ShowBase
from direct.task import Task
from direct.gui.OnscreenText import OnscreenText
from direct.gui.DirectGui import DirectFrame, DirectLabel
from panda3d.core import (
    Point3, Vec3, Vec4,
    AmbientLight, DirectionalLight,
    TextNode, CardMaker,
    NodePath, GeomNode,
    GeomVertexFormat, GeomVertexData, GeomVertexWriter,
    Geom, GeomTriangles,
    LineSegs,
    WindowProperties, AntialiasAttrib,
)
import math
import threading
import queue
import time
import colorsys

from warehouse_model import (
    Warehouse, AGV, AGVState, StorageSlot, Item, ItemType,
    Order, OrderPriority, Position
)
import simpy


class WarehouseVisualization(ShowBase):
    """3D vizualizace skladu pomocí Panda3D"""

    def __init__(self, warehouse: Warehouse, simulation_speed: float = 10.0):
        ShowBase.__init__(self)

        self.warehouse = warehouse
        self.simulation_speed = simulation_speed

        self.disableMouse()

        # Nastavení okna
        props = WindowProperties()
        props.setTitle("Automatizovany sklad - SimPy simulace")
        props.setSize(1600, 900)
        self.win.requestProperties(props)

        self.render.setAntialias(AntialiasAttrib.MAuto)
        self.setBackgroundColor(0.15, 0.15, 0.18, 1)

        # Slovníky pro 3D objekty
        self.agv_nodes: dict[int, NodePath] = {}
        self.slot_nodes: dict[tuple, NodePath] = {}
        self.item_nodes: dict[int, NodePath] = {}
        self.path_lines: dict[int, NodePath] = {}  # Trasy AGV

        # Fronta pro komunikaci mezi vlákny
        self.event_queue = queue.Queue()

        # Stav simulace
        self.simulation_running = True
        self.simulation_paused = False

        # Inicializace scény
        self._setup_camera()
        self._setup_lighting()
        self._create_floor()
        self._create_warehouse_structure()
        self._create_stations()
        self._create_agvs()
        self._setup_ui()

        self._register_callbacks()

        self.sim_thread = threading.Thread(target=self._run_simulation, daemon=True)
        self.sim_thread.start()

        self.taskMgr.add(self._update_task, "update_task")
        self._setup_controls()

    def _setup_camera(self):
        """Nastavení kamery"""
        self.camera_distance = 100
        self.camera_heading = 45
        self.camera_pitch = -40
        self.camera_target = Point3(
            self.warehouse.width / 2,
            self.warehouse.depth / 2,
            0
        )
        self._update_camera()

        self.accept("mouse1", self._start_drag)
        self.accept("mouse1-up", self._stop_drag)
        self.accept("wheel_up", self._zoom_in)
        self.accept("wheel_down", self._zoom_out)
        self.dragging = False
        self.last_mouse_pos = None

    def _update_camera(self):
        heading_rad = math.radians(self.camera_heading)
        pitch_rad = math.radians(self.camera_pitch)

        x = self.camera_distance * math.cos(pitch_rad) * math.sin(heading_rad)
        y = self.camera_distance * math.cos(pitch_rad) * math.cos(heading_rad)
        z = self.camera_distance * math.sin(-pitch_rad)

        self.camera.setPos(
            self.camera_target.x + x,
            self.camera_target.y - y,
            self.camera_target.z + z
        )
        self.camera.lookAt(self.camera_target)

    def _start_drag(self):
        self.dragging = True
        if self.mouseWatcherNode.hasMouse():
            self.last_mouse_pos = (
                self.mouseWatcherNode.getMouseX(),
                self.mouseWatcherNode.getMouseY()
            )

    def _stop_drag(self):
        self.dragging = False
        self.last_mouse_pos = None

    def _zoom_in(self):
        self.camera_distance = max(20, self.camera_distance - 8)
        self._update_camera()

    def _zoom_out(self):
        self.camera_distance = min(250, self.camera_distance + 8)
        self._update_camera()

    def _setup_lighting(self):
        ambient = AmbientLight("ambient")
        ambient.setColor(Vec4(0.5, 0.5, 0.55, 1))
        self.render.setLight(self.render.attachNewNode(ambient))

        sun = DirectionalLight("sun")
        sun.setColor(Vec4(0.8, 0.8, 0.75, 1))
        sun_np = self.render.attachNewNode(sun)
        sun_np.setHpr(45, -50, 0)
        self.render.setLight(sun_np)

        fill = DirectionalLight("fill")
        fill.setColor(Vec4(0.3, 0.3, 0.4, 1))
        fill_np = self.render.attachNewNode(fill)
        fill_np.setHpr(-135, -30, 0)
        self.render.setLight(fill_np)

    def _create_floor(self):
        cm = CardMaker("floor")
        margin = 20
        cm.setFrame(-margin, self.warehouse.width + margin, -margin - 10, self.warehouse.depth + margin)

        floor = self.render.attachNewNode(cm.generate())
        floor.setP(-90)
        floor.setZ(-0.02)
        floor.setColor(0.2, 0.2, 0.22, 1)

        # Vyznač uličky světlejší barvou
        self._create_aisles()

        self._create_grid()

    def _create_aisles(self):
        """Vytvoření vizuálních uliček - cesty pro AGV"""
        aisle_color = (0.35, 0.35, 0.4, 1)
        main_aisle_color = (0.4, 0.4, 0.45, 1)

        # Hlavní ulička (horizontální) na spodku
        main_aisle_y = self.warehouse.main_aisle_y
        cm = CardMaker("main_aisle")
        cm.setFrame(-10, self.warehouse.width + 10, main_aisle_y - 3, main_aisle_y + 2)
        aisle = self.render.attachNewNode(cm.generate())
        aisle.setP(-90)
        aisle.setZ(-0.01)
        aisle.setColor(*main_aisle_color)

        # Vertikální uličky mezi regály
        aisle_width = self.warehouse.aisle_width
        for aisle_x in self.warehouse.aisle_x_positions:
            cm = CardMaker(f"aisle_{aisle_x}")
            cm.setFrame(aisle_x - aisle_width/2, aisle_x + aisle_width/2,
                       main_aisle_y, self.warehouse.rows * self.warehouse.slot_depth + 5)
            v_aisle = self.render.attachNewNode(cm.generate())
            v_aisle.setP(-90)
            v_aisle.setZ(-0.01)
            v_aisle.setColor(*aisle_color)

    def _create_grid(self):
        lines = LineSegs()
        lines.setColor(0.3, 0.3, 0.33, 1)
        lines.setThickness(1)

        grid_size = 5
        for x in range(0, int(self.warehouse.width) + grid_size, grid_size):
            lines.moveTo(x, -10, 0.01)
            lines.drawTo(x, self.warehouse.depth + 5, 0.01)

        for y in range(0, int(self.warehouse.depth) + grid_size, grid_size):
            lines.moveTo(-5, y, 0.01)
            lines.drawTo(self.warehouse.width + 5, y, 0.01)

        self.render.attachNewNode(lines.create())

    def _create_box(self, width, height, depth, color):
        format = GeomVertexFormat.getV3n3c4()
        vdata = GeomVertexData("box", format, Geom.UHStatic)

        vertex = GeomVertexWriter(vdata, "vertex")
        normal = GeomVertexWriter(vdata, "normal")
        color_writer = GeomVertexWriter(vdata, "color")

        w, h, d = width / 2, height / 2, depth / 2

        vertices = [
            (-w, -d, -h), (w, -d, -h), (w, d, -h), (-w, d, -h),
            (-w, -d, h), (w, -d, h), (w, d, h), (-w, d, h)
        ]

        faces = [
            ([0, 1, 5, 4], (0, -1, 0)),
            ([2, 3, 7, 6], (0, 1, 0)),
            ([0, 3, 7, 4], (-1, 0, 0)),
            ([1, 2, 6, 5], (1, 0, 0)),
            ([4, 5, 6, 7], (0, 0, 1)),
            ([0, 1, 2, 3], (0, 0, -1))
        ]

        for face_verts, norm in faces:
            for vi in face_verts:
                v = vertices[vi]
                vertex.addData3(v[0], v[1], v[2])
                normal.addData3(norm[0], norm[1], norm[2])
                color_writer.addData4(color[0], color[1], color[2], color[3] if len(color) > 3 else 1.0)

        tris = GeomTriangles(Geom.UHStatic)
        for i in range(6):
            base = i * 4
            tris.addVertices(base, base + 1, base + 2)
            tris.addVertices(base, base + 2, base + 3)

        geom = Geom(vdata)
        geom.addPrimitive(tris)

        node = GeomNode("box")
        node.addGeom(geom)

        return NodePath(node)

    def _create_warehouse_structure(self):
        shelf_color = (0.45, 0.45, 0.5, 1)
        frame_color = (0.3, 0.3, 0.35, 1)

        for slot in self.warehouse.storage_slots:
            if slot.level == 0:
                for dx, dy in [(-0.4, -0.3), (0.4, -0.3), (-0.4, 0.3), (0.4, 0.3)]:
                    post = self._create_box(0.08, self.warehouse.levels * 2 + 0.5, 0.08, frame_color)
                    post.setPos(slot.position.x + dx, slot.position.y + dy, self.warehouse.levels)
                    post.reparentTo(self.render)

            shelf = self._create_box(1.5, 0.08, 1.1, shelf_color)
            shelf.setPos(slot.position.x, slot.position.y, slot.position.z + 0.04)
            shelf.reparentTo(self.render)

            key = (slot.row, slot.col, slot.level)
            self.slot_nodes[key] = shelf

    def _create_stations(self):
        # === PRIJEM ZBOZI (zelena) - vlevo ===
        rx, ry = self.warehouse.receiving_station.x, self.warehouse.receiving_station.y
        receiving = self._create_box(6, 3, 4, (0.2, 0.55, 0.25, 1))
        receiving.setPos(rx - 5, ry, 1.5)
        receiving.reparentTo(self.render)

        # Rampa
        ramp = self._create_box(3, 0.2, 2, (0.3, 0.65, 0.35, 1))
        ramp.setPos(rx - 2, ry, 0.1)
        ramp.reparentTo(self.render)

        self._create_label("PRIJEM ZBOZI", Point3(rx - 5, ry, 4),
                          scale=0.06, color=(0.3, 0.9, 0.4, 1))
        self._create_label("Nove zbozi prichazi", Point3(rx - 5, ry, 3.4),
                          scale=0.03, color=(0.7, 0.7, 0.7, 1))

        # === EXPEDICE (cervena) - vpravo ===
        ex, ey = self.warehouse.expedition_station.x, self.warehouse.expedition_station.y
        expedition = self._create_box(6, 3, 4, (0.6, 0.2, 0.2, 1))
        expedition.setPos(ex + 5, ey, 1.5)
        expedition.reparentTo(self.render)

        ramp2 = self._create_box(3, 0.2, 2, (0.7, 0.3, 0.3, 1))
        ramp2.setPos(ex + 2, ey, 0.1)
        ramp2.reparentTo(self.render)

        self._create_label("EXPEDICE", Point3(ex + 5, ey, 4),
                          scale=0.06, color=(1, 0.4, 0.4, 1))
        self._create_label("Objednavky odchazi", Point3(ex + 5, ey, 3.4),
                          scale=0.03, color=(0.7, 0.7, 0.7, 1))

        # === PICKING/BALICI STANICE (modre) ===
        for i, pos in enumerate(self.warehouse.picking_stations):
            picking = self._create_box(3, 2, 3, (0.2, 0.35, 0.65, 1))
            picking.setPos(pos.x, pos.y, 1)
            picking.reparentTo(self.render)

            self._create_label(f"BALENI {i+1}", Point3(pos.x, pos.y, 3),
                             scale=0.04, color=(0.4, 0.6, 1, 1))

        # === NABIJECI STANICE (zlute) - na konci ulicek ===
        for i, pos in enumerate(self.warehouse.charging_stations):
            # Žlutá plocha
            base = self._create_box(3, 0.15, 3, (0.8, 0.7, 0.1, 1))
            base.setPos(pos.x, pos.y, 0.08)
            base.reparentTo(self.render)

            # Nabíjecí sloupek
            pillar = self._create_box(0.4, 1.8, 0.4, (0.9, 0.8, 0.2, 1))
            pillar.setPos(pos.x, pos.y + 1.2, 0.9)
            pillar.reparentTo(self.render)

            self._create_label(f"NABIJENI {i+1}", Point3(pos.x, pos.y, 2.5),
                             scale=0.035, color=(1, 0.9, 0.3, 1))

    def _create_label(self, text: str, pos: Point3, scale: float = 0.05, color=(1, 1, 1, 1)):
        text_node = TextNode("label")
        text_node.setText(text)
        text_node.setAlign(TextNode.ACenter)

        text_np = self.render.attachNewNode(text_node)
        text_np.setPos(pos)
        text_np.setScale(scale)
        text_np.setBillboardPointEye()
        text_np.setColor(*color)

    def _create_agvs(self):
        for agv in self.warehouse.agvs:
            self._create_agv_model(agv)

    def _create_agv_model(self, agv: AGV):
        agv_node = self.render.attachNewNode(f"agv_{agv.id}")

        # Hezčí barvy pro AGV
        colors = [
            (0.9, 0.3, 0.3),   # červená
            (0.3, 0.7, 0.9),   # světle modrá
            (0.9, 0.6, 0.2),   # oranžová
            (0.4, 0.8, 0.4),   # zelená
            (0.7, 0.4, 0.9),   # fialová
            (0.9, 0.9, 0.3),   # žlutá
            (0.3, 0.9, 0.7),   # tyrkysová
            (0.9, 0.4, 0.6),   # růžová
            (0.5, 0.5, 0.9),   # světle fialová
            (0.8, 0.5, 0.3),   # hnědá
            (0.4, 0.6, 0.3),   # olivová
            (0.6, 0.3, 0.3),   # tmavě červená
        ]
        color = colors[agv.id % len(colors)]

        # Hlavní tělo - zaoblený vzhled
        body = self._create_box(1.4, 0.7, 1.0, (*color, 1))
        body.setZ(0.35)
        body.reparentTo(agv_node)

        # Střecha
        roof = self._create_box(1.0, 0.15, 0.7, (*[c * 0.8 for c in color], 1))
        roof.setZ(0.8)
        roof.reparentTo(agv_node)

        # Kolečka
        wheel_color = (0.15, 0.15, 0.15, 1)
        for dx, dy in [(-0.5, -0.35), (0.5, -0.35), (-0.5, 0.35), (0.5, 0.35)]:
            wheel = self._create_box(0.2, 0.18, 0.35, wheel_color)
            wheel.setPos(dx, dy, 0.12)
            wheel.reparentTo(agv_node)

        # Stavové světlo (větší, viditelnější)
        light = self._create_box(0.3, 0.4, 0.3, (0.9, 0.9, 0.1, 1))
        light.setZ(1.0)
        light.reparentTo(agv_node)
        agv_node.setPythonTag("light", light)

        # Baterie - vizuální indikátor
        battery_bg = self._create_box(1.0, 0.2, 0.1, (0.2, 0.2, 0.2, 1))
        battery_bg.setPos(0, 0, 1.15)
        battery_bg.reparentTo(agv_node)

        battery_bar = self._create_box(0.95, 0.2, 0.08, (0.2, 0.8, 0.2, 1))
        battery_bar.setPos(0, 0, 1.15)
        battery_bar.reparentTo(agv_node)
        agv_node.setPythonTag("battery_bar", battery_bar)

        # ID číslo
        id_text = TextNode(f"agv_id_{agv.id}")
        id_text.setText(f"#{agv.id}")
        id_text.setAlign(TextNode.ACenter)
        id_np = agv_node.attachNewNode(id_text)
        id_np.setScale(0.04)
        id_np.setPos(0, 0, 1.4)
        id_np.setBillboardPointEye()
        id_np.setColor(1, 1, 1, 1)

        agv_node.setPos(agv.position.x, agv.position.y, 0)
        self.agv_nodes[agv.id] = agv_node

        # Inicializace čáry pro trasu
        self.path_lines[agv.id] = None

    def _update_agv_visual(self, agv: AGV):
        if agv.id not in self.agv_nodes:
            return

        node = self.agv_nodes[agv.id]

        # Použij interpolovanou pozici pro plynulý pohyb
        current_sim_time = self.warehouse.env.now
        pos = agv.get_interpolated_position(current_sim_time)
        node.setPos(pos.x, pos.y, 0)

        # Baterie
        battery_bar = node.getPythonTag("battery_bar")
        if battery_bar:
            scale = agv.battery_level / 100.0
            battery_bar.setSx(max(0.01, scale * 0.95))

            if agv.battery_level > 50:
                battery_bar.setColor(0.2, 0.85, 0.2, 1)
            elif agv.battery_level > 20:
                battery_bar.setColor(0.95, 0.75, 0.1, 1)
            else:
                battery_bar.setColor(0.95, 0.2, 0.2, 1)

        # Stavové světlo
        light = node.getPythonTag("light")
        if light:
            state_colors = {
                AGVState.IDLE: (0.2, 0.9, 0.2, 1),      # zelená - čeká
                AGVState.MOVING: (0.2, 0.5, 0.95, 1),   # modrá - jede
                AGVState.PICKING: (0.95, 0.8, 0.1, 1),  # žlutá - nakládá
                AGVState.DROPPING: (0.95, 0.5, 0.1, 1), # oranžová - vykládá
                AGVState.CHARGING: (0.95, 0.95, 0.3, 1),# světle žlutá - nabíjí
                AGVState.BROKEN: (0.95, 0.1, 0.1, 1),   # červená - porucha
                AGVState.MAINTENANCE: (0.8, 0.3, 0.8, 1)# fialová - oprava
            }
            color = state_colors.get(agv.state, (0.5, 0.5, 0.5, 1))
            light.setColor(*color)

        # Aktualizace trasy
        self._update_agv_path(agv)

    def _update_agv_path(self, agv: AGV):
        """Vykreslení trasy AGV"""
        # Smazat starou cestu
        if self.path_lines.get(agv.id):
            self.path_lines[agv.id].removeNode()
            self.path_lines[agv.id] = None

        # Pokud má cíl, vykresli čáru
        if agv.target_position and agv.state == AGVState.MOVING:
            lines = LineSegs()

            # Barva podle AGV
            colors = [
                (0.9, 0.3, 0.3, 0.6),
                (0.3, 0.7, 0.9, 0.6),
                (0.9, 0.6, 0.2, 0.6),
                (0.4, 0.8, 0.4, 0.6),
                (0.7, 0.4, 0.9, 0.6),
                (0.9, 0.9, 0.3, 0.6),
            ]
            color = colors[agv.id % len(colors)]
            lines.setColor(*color)
            lines.setThickness(3)

            # Začni z interpolované (aktuální) pozice
            current_sim_time = self.warehouse.env.now
            current_pos = agv.get_interpolated_position(current_sim_time)
            lines.moveTo(current_pos.x, current_pos.y, 0.1)

            # Přes zbývající cestu
            for pos in agv.current_path:
                lines.drawTo(pos.x, pos.y, 0.1)

            path_node = self.render.attachNewNode(lines.create())
            self.path_lines[agv.id] = path_node

    def _create_item_model(self, item: Item, position: Position):
        type_colors = {
            ItemType.SMALL: (0.4, 0.65, 0.95, 1),
            ItemType.MEDIUM: (0.5, 0.85, 0.45, 1),
            ItemType.LARGE: (0.95, 0.65, 0.3, 1),
            ItemType.FRAGILE: (0.95, 0.45, 0.75, 1),
            ItemType.HEAVY: (0.55, 0.45, 0.35, 1)
        }

        type_sizes = {
            ItemType.SMALL: (0.35, 0.35, 0.35),
            ItemType.MEDIUM: (0.5, 0.45, 0.45),
            ItemType.LARGE: (0.7, 0.55, 0.55),
            ItemType.FRAGILE: (0.45, 0.45, 0.45),
            ItemType.HEAVY: (0.55, 0.55, 0.55)
        }

        color = type_colors.get(item.item_type, (0.5, 0.5, 0.5, 1))
        size = type_sizes.get(item.item_type, (0.4, 0.4, 0.4))

        item_node = self._create_box(*size, color)
        item_node.setPos(position.x, position.y, position.z + size[2] / 2 + 0.1)
        item_node.reparentTo(self.render)

        self.item_nodes[item.id] = item_node
        return item_node

    def _remove_item_model(self, item_id: int):
        if item_id in self.item_nodes:
            self.item_nodes[item_id].removeNode()
            del self.item_nodes[item_id]

    def _setup_ui(self):
        # === HLAVNÍ STATISTIKY (vlevo) ===
        self.stats_text = OnscreenText(
            text="Nacitani...",
            pos=(-1.55, 0.92),
            scale=0.042,
            fg=(1, 1, 1, 1),
            align=TextNode.ALeft,
            mayChange=True
        )

        # === LEGENDA (vpravo nahore) ===
        legend_title = OnscreenText(
            text="=== VYSVETLIVKY ===",
            pos=(1.55, 0.92),
            scale=0.04,
            fg=(1, 0.9, 0.3, 1),
            align=TextNode.ARight,
            mayChange=False
        )

        legend_text = """STANICE VE SKLADU:
Zelena budova = PRIJEM (nove zbozi prichazi)
Cervena budova = EXPEDICE (objednavky odchazi)
Modre budovy = BALICI STANICE (priprava zasilek)
Zlute plochy = NABIJENI (dobijeni AGV robotu)

STAVY AGV ROBOTU (svetlo na strese):
Zelene svetlo = Ceka na ukol
Modre svetlo = Jede (prepravuje zbozi)
Zlute svetlo = Naklada/vyklada zbozi
Oranzove svetlo = Vyklada na stanici
Svetle zlute = Nabiji baterii
Cervene svetlo = Porucha!
Fialove svetlo = Probiha oprava

OVLADANI KAMERY:
Mys + leve tlacitko = Otaceni pohledu
Kolecko mysi = Priblizeni/Oddaleni
W/A/S/D = Posun kamery
Mezernik = Pozastavit/Spustit
+/- = Rychlost simulace
R = Reset kamery
ESC = Ukoncit"""

        OnscreenText(
            text=legend_text,
            pos=(1.55, 0.85),
            scale=0.028,
            fg=(0.85, 0.85, 0.85, 1),
            align=TextNode.ARight,
            mayChange=False
        )

        # === SPODNÍ PANEL ===
        self.speed_text = OnscreenText(
            text=f"Rychlost simulace: {self.simulation_speed:.0f}x",
            pos=(0, -0.92),
            scale=0.045,
            fg=(1, 0.9, 0.2, 1),
            align=TextNode.ACenter,
            mayChange=True
        )

        self.status_text = OnscreenText(
            text="SIMULACE BEZI",
            pos=(0, -0.85),
            scale=0.035,
            fg=(0.3, 0.9, 0.3, 1),
            align=TextNode.ACenter,
            mayChange=True
        )

    def _setup_controls(self):
        self.accept("space", self._toggle_pause)
        self.accept("r", self._reset_camera)
        self.accept("+", self._increase_speed)
        self.accept("=", self._increase_speed)
        self.accept("-", self._decrease_speed)

        self.accept("w", self._move_camera, ["forward"])
        self.accept("s", self._move_camera, ["backward"])
        self.accept("a", self._move_camera, ["left"])
        self.accept("d", self._move_camera, ["right"])

        self.accept("escape", self._quit)

    def _toggle_pause(self):
        self.simulation_paused = not self.simulation_paused
        if self.simulation_paused:
            self.status_text.setText("[ POZASTAVENO ]")
            self.status_text.setFg((1, 0.5, 0.2, 1))
        else:
            self.status_text.setText("SIMULACE BEZI")
            self.status_text.setFg((0.3, 0.9, 0.3, 1))

    def _reset_camera(self):
        self.camera_distance = 100
        self.camera_heading = 45
        self.camera_pitch = -40
        self.camera_target = Point3(self.warehouse.width / 2, self.warehouse.depth / 2, 0)
        self._update_camera()

    def _increase_speed(self):
        self.simulation_speed = min(100, self.simulation_speed * 1.5)
        self.speed_text.setText(f"Rychlost simulace: {self.simulation_speed:.0f}x")

    def _decrease_speed(self):
        self.simulation_speed = max(1, self.simulation_speed / 1.5)
        self.speed_text.setText(f"Rychlost simulace: {self.simulation_speed:.0f}x")

    def _move_camera(self, direction):
        speed = 5
        if direction == "forward":
            self.camera_target.y += speed
        elif direction == "backward":
            self.camera_target.y -= speed
        elif direction == "left":
            self.camera_target.x -= speed
        elif direction == "right":
            self.camera_target.x += speed
        self._update_camera()

    def _quit(self):
        self.simulation_running = False
        self.userExit()

    def _register_callbacks(self):
        def on_item_stored(item, slot):
            self.event_queue.put(("item_stored", item, slot))

        def on_item_picked(item, slot):
            self.event_queue.put(("item_picked", item, slot))

        def on_order_completed(order):
            self.event_queue.put(("order_completed", order))

        for agv in self.warehouse.agvs:
            def make_callback(a):
                return lambda x: self.event_queue.put(("agv_update", a))
            agv.on_state_change = make_callback(agv)
            agv.on_position_change = make_callback(agv)

        self.warehouse.on_item_stored = on_item_stored
        self.warehouse.on_item_picked = on_item_picked
        self.warehouse.on_order_completed = on_order_completed

    def _run_simulation(self):
        sim_step = 0.1

        while self.simulation_running:
            if not self.simulation_paused:
                self.warehouse.env.run(
                    until=self.warehouse.env.now + sim_step * self.simulation_speed
                )
            time.sleep(sim_step)

    def _update_task(self, task):
        while not self.event_queue.empty():
            try:
                event = self.event_queue.get_nowait()
                self._handle_event(event)
            except queue.Empty:
                break

        for agv in self.warehouse.agvs:
            self._update_agv_visual(agv)

        if self.dragging and self.mouseWatcherNode.hasMouse():
            current_pos = (
                self.mouseWatcherNode.getMouseX(),
                self.mouseWatcherNode.getMouseY()
            )
            if self.last_mouse_pos:
                dx = current_pos[0] - self.last_mouse_pos[0]
                dy = current_pos[1] - self.last_mouse_pos[1]
                self.camera_heading -= dx * 100
                self.camera_pitch = max(-80, min(-10, self.camera_pitch + dy * 50))
                self._update_camera()
            self.last_mouse_pos = current_pos

        self._update_stats()
        return Task.cont

    def _handle_event(self, event):
        event_type = event[0]

        if event_type == "item_stored":
            item, slot = event[1], event[2]
            self._create_item_model(item, slot.position)

        elif event_type == "item_picked":
            item, slot = event[1], event[2]
            self._remove_item_model(item.id)

        elif event_type == "order_completed":
            pass

        elif event_type == "agv_update":
            agv = event[1]
            self._update_agv_visual(agv)

    def _update_stats(self):
        stats = self.warehouse.get_statistics()

        # Formát času
        time_sec = stats['time']
        hours = int(time_sec // 3600)
        mins = int((time_sec % 3600) // 60)
        secs = int(time_sec % 60)
        time_str = f"{hours:02d}:{mins:02d}:{secs:02d}"

        text = f"""=== PREHLED SKLADU ===
Cas simulace: {time_str}

--- ZBOZI ---
Prijato do skladu: {stats['items_received']} ks
Odeslano zakaznikum: {stats['items_shipped']} ks
Zaplnenost skladu: {stats['storage_utilization']:.1f}%

--- OBJEDNAVKY ---
Dokonceno: {stats['orders_completed']}
Ceka na zpracovani: {stats['orders_pending']}
Prumerny cas: {stats['avg_order_time']:.0f}s

--- AGV ROBOTI ({len(self.warehouse.agvs)}) ---
Cekaji: {stats['agv_states'].get('idle', 0)}
Jedou: {stats['agv_states'].get('moving', 0)}
Nakladaji: {stats['agv_states'].get('picking', 0)}
Vykladaji: {stats['agv_states'].get('dropping', 0)}
Nabiji se: {stats['agv_states'].get('charging', 0)}
Porouchane: {stats['agv_states'].get('broken', 0)}
Celkem poruch: {stats['total_breakdowns']}"""

        self.stats_text.setText(text)


def main():
    print("=" * 50)
    print("  AUTOMATIZOVANY SKLAD - SimPy + Panda3D")
    print("=" * 50)
    print()

    config = {
        'rows': 8,
        'cols': 16,
        'levels': 3,
        'num_agvs': 5,
        'num_charging_stations': 2,
        'num_picking_stations': 2
    }

    print(f"Konfigurace skladu:")
    print(f"  Regaly: {config['rows']}x{config['cols']}x{config['levels']} = {config['rows']*config['cols']*config['levels']} slotu")
    print(f"  AGV robotu: {config['num_agvs']}")
    print(f"  Nabijeci stanice: {config['num_charging_stations']}")
    print(f"  Balici stanice: {config['num_picking_stations']}")
    print()

    env = simpy.Environment()
    warehouse = Warehouse(env, config)
    warehouse.run()

    print("Spoustim vizualizaci...")
    print()

    app = WarehouseVisualization(warehouse, simulation_speed=10.0)
    app.run()


if __name__ == "__main__":
    main()
