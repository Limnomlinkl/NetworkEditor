import tkinter as tk
from tkinter import messagebox, simpledialog, colorchooser, filedialog
import math
import os
import shutil
import zipfile
import sqlite3
import tempfile
from PIL import Image, ImageGrab, ImageTk
import settings as app_settings

class Port:
    def __init__(self, device, x, y, name=""):
        self.device = device
        self.x = x
        self.y = y
        self.name = name
        self.lines = []
        self.canvas_items = []

    def get_abs_pos(self):
        angle = self.device.angle
        x, y = self.x, self.y
        if angle == 90:
            x, y = -y, x
        elif angle == 180:
            x, y = -x, -y
        elif angle == 270:
            x, y = y, -x
        return self.device.x + x, self.device.y + y


class Device:
    def __init__(self, x, y, dev_type, num_ports=0, rows=None):
        self.x = x
        self.y = y
        self.type = dev_type
        self.num_ports = num_ports
        self.ports = []
        self.angle = 0
        self.is_node = (dev_type == "узел")
        self.custom_name = ""
        self.canvas_items = []
        self.user_width = None
        self.user_height = None
        self.user_rows = rows
        self.user_gap = None
        self.user_port_radius = None
        if self.is_node:
            self.width = 0
            self.height = 0
        else:
            dev_settings = app_settings.settings.get("device_defaults", {}).get(dev_type, {})
            self.width = dev_settings.get("width", 80)
            self.height = dev_settings.get("height", 40)
        self.update_ports()

    def get_display_name(self):
        if self.is_node:
            return self.custom_name if self.custom_name else "узел"
        if self.type == "переход_вверх":
            return "Переход вверх"
        if self.type == "переход_вниз":
            return "Переход вниз"
        if self.type == "транзит":
            return "Транзит"
        if self.custom_name:
            return f"{self.type} {self.custom_name}"
        return self.type

    def set_size(self, new_width, new_height):
        # Убираем ограничение >20, разрешаем от 5 до 700 (проверка будет в диалоге)
        if new_width >= 5 and new_height >= 5:
            self.user_width = new_width
            self.user_height = new_height
            self.width = new_width
            self.height = new_height
            self.update_ports()

    def update_ports(self):
        self.ports = []
        if self.is_node:
            self.ports.append(Port(self, 0, 0, ""))
            return

        if self.type in ["коммутатор", "кросс"]:
            radius = self.user_port_radius if self.user_port_radius is not None else app_settings.settings.get(
                "port_radius", 5)
            gap = self.user_gap if self.user_gap is not None else app_settings.settings.get("port_gap", 6)
            offset = 12
            n = self.num_ports if self.num_ports > 0 else 4

            rows = self.user_rows if self.user_rows is not None else 1
            if n % rows != 0:
                rows = 1
            ports_per_row = n // rows

            min_width = 2 * offset + 2 * radius + (rows - 1) * (
                        gap + 2 * radius) if rows > 1 else 2 * offset + 2 * radius
            min_height = 2 * offset + ports_per_row * (2 * radius + gap) - gap

            w = self.user_width if self.user_width is not None else max(80, min_width)
            h = self.user_height if self.user_height is not None else max(40, min_height)

            if w < min_width:
                w = min_width
            if h < min_height:
                h = min_height

            self.width = w
            self.height = h

            # ----- Расчет позиций портов -----
            if ports_per_row == 1:
                y_positions = [0]
            else:
                usable_h = max(10, h - 2 * offset)
                step = usable_h / (ports_per_row - 1) if ports_per_row > 1 else 0
                y_positions = [offset + i * step for i in range(ports_per_row)]
            y_centers = [y - h / 2 for y in y_positions]

            if rows == 1:
                for i in range(n):
                    y = y_centers[i] if i < len(y_centers) else 0
                    self.ports.append(Port(self, w / 2, y, f"P{i + 1}"))
            else:
                col_offset = 16
                left_rows = rows // 2
                x_offsets = []
                for r in range(rows):
                    if r < left_rows:
                        x_offsets.append(-col_offset * (left_rows - r))
                    else:
                        x_offsets.append(col_offset * (r - left_rows + 1))
                for r in range(rows):
                    x_off = x_offsets[r]
                    for i in range(ports_per_row):
                        port_index = r * ports_per_row + i
                        if port_index >= n:
                            break
                        y = y_centers[i]
                        self.ports.append(Port(self, w / 2 + x_off, y, f"P{port_index + 1}"))
            return

        # ------------------ Остальные типы ------------------
        elif self.type == "роутер":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get("роутер", {}).get("width", 80)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get("роутер", {}).get("height", 40)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, 0, "WAN"))
            spacing = h / 5
            for i in range(4):
                y = spacing * (i + 1) - h / 2
                self.ports.append(Port(self, w / 2, y, f"LAN{i + 1}"))

        elif self.type == "сервер":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get("сервер", {}).get("width", 80)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get("сервер", {}).get("height", 40)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, -h / 3, "Вход"))
            self.ports.append(Port(self, -w / 2, h / 3, "Выход"))

        elif self.type == "камера":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get("камера", {}).get("width", 60)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get("камера", {}).get("height", 60)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, 0, "Видео"))

        elif self.type == "компьютер":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get("компьютер", {}).get("width", 80)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get("компьютер", {}).get("height", 40)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, 0, "Сеть"))

        elif self.type == "муфта":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get("муфта", {}).get("width", 80)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get("муфта", {}).get("height", 40)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, 0, "Вход"))
            self.ports.append(Port(self, w / 2, 0, "Выход"))

        elif self.type == "принтер":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get("принтер", {}).get("width", 80)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get("принтер", {}).get("height", 40)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, 0, "Сеть"))

        elif self.type == "переход_вверх" or self.type == "переход_вниз":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get(self.type, {}).get("width", 60)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get(self.type, {}).get("height", 30)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, 0, "Линия"))

        elif self.type == "транзит":
            w = self.user_width if self.user_width is not None else app_settings.settings.get("device_defaults", {}).get("транзит", {}).get("width", 80)
            h = self.user_height if self.user_height is not None else app_settings.settings.get("device_defaults", {}).get("транзит", {}).get("height", 30)
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h

        else:
            w = self.user_width if self.user_width is not None else 80
            h = self.user_height if self.user_height is not None else 40
            if w < 20: w = 20
            if h < 20: h = 20
            self.width = w
            self.height = h
            self.ports.append(Port(self, -w / 2, 0, "Port"))

    def rotate(self):
        self.angle = (self.angle + 90) % 360
        self.width, self.height = self.height, self.width

    def draw(self, canvas, scale, offset_x, offset_y):
        self.canvas_items.clear()
        for p in self.ports:
            p.canvas_items.clear()

        if self.is_node:
            p = self.ports[0]
            px, py = p.get_abs_pos()
            px = px * scale + offset_x
            py = py * scale + offset_y
            r = app_settings.settings.get("node_radius", 4) * scale
            node_settings = app_settings.settings.get("device_defaults", {}).get("узел", {})
            fill = node_settings.get("fill", "white")
            outline = node_settings.get("outline", "black")
            item = canvas.create_oval(px - r, py - r, px + r, py + r, fill=fill, outline=outline, width=2, tags="port")
            p.canvas_items.append(item)
            if self.custom_name:
                text_y = py + 10 * scale
                item = canvas.create_text(px, text_y, text=self.custom_name,
                                          font=("Calibri", int(8 * scale), "bold"),
                                          fill="black", tags="device_text")
                self.canvas_items.append(item)
            return

        dev_settings = app_settings.settings.get("device_defaults", {}).get(self.type, {})
        fill_color = dev_settings.get("fill", "lightgray")
        outline_color = dev_settings.get("outline", "black")
        outline_width = app_settings.settings.get("device_outline_width", 2)

        x1 = self.x * scale + offset_x - self.width/2 * scale
        y1 = self.y * scale + offset_y - self.height/2 * scale
        x2 = self.x * scale + offset_x + self.width/2 * scale
        y2 = self.y * scale + offset_y + self.height/2 * scale

        if self.type == "камера":
            item = canvas.create_oval(x1, y1, x2, y2, fill=fill_color, outline=outline_color, width=outline_width, tags="device")
        else:
            item = canvas.create_rectangle(x1, y1, x2, y2, fill=fill_color, outline=outline_color, width=outline_width, tags="device")
        self.canvas_items.append(item)

        label_size = app_settings.settings.get("device_label_size", 10)
        text_y = y2 + 15 * scale
        item = canvas.create_text((x1+x2)/2, text_y,
                                  text=self.get_display_name(),
                                  font=("Calibri", int(label_size * scale), "bold"),
                                  fill="black", tags="device_text")
        self.canvas_items.append(item)

        port_radius = app_settings.settings.get("port_radius", 5) * scale
        port_label_size = app_settings.settings.get("port_label_size", 8)
        for p in self.ports:
            px, py = p.get_abs_pos()
            px = px * scale + offset_x
            py = py * scale + offset_y
            item = canvas.create_oval(px - port_radius, py - port_radius, px + port_radius, py + port_radius,
                                      fill="white", outline="black", width=2, tags="port")
            p.canvas_items.append(item)
            if scale > 1.5 and p.name:
                item = canvas.create_text(px + port_radius + 5, py, text=p.name,
                                          font=("Calibri", int(port_label_size * scale)),
                                          fill="black", anchor="w", tags="port_text")
                p.canvas_items.append(item)


class NetworkEditor:
    def __init__(self, root):
        self.root = root
        self.root.title("Сетевой редактор")
        self.root.geometry("800x600")

        self.copied_line_color = 'blue'  # цвет по умолчанию

        self.undo_stack = []
        self.redo_stack = []
        self.max_undo = 20
        self.undo_blocked = False  # флаг, чтобы не записывать повторно при восстановлении

        self.ruler_center = None  # центр линейки в логических координатах (x, y)

        self.ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200)

        # Метрики
        self.metric_groups = {
            'ruler': {'devices': [], 'lines': []},
            'angle': {'devices': [], 'lines': []},
            'tape': {'devices': [], 'lines': []}
        }
        self.metric_ruler = None
        self.show_metrics = True
        self.ruler_data = (200, 100)  # (пиксели, сантиметры) — всегда 100 см
        self.angle_nodes = []
        self.tape_nodes = []
        self.metric_tool_active = False
        self.metric_mode = None
        self.dragging_metric_node = None  # для перетаскивания узлов метрик

        self.tool_mode = 'select'
        self.area_start = None
        self.area_rect = None
        self.grid_enabled = app_settings.settings.get("grid_enabled", True)
        self.grid_size = app_settings.settings.get("grid_size", 20)
        self.root.bind('<F11>', self.toggle_fullscreen)
        self.root.bind('<Escape>', self.exit_fullscreen)
        self.root.bind('<Control-z>', self.undo)
        self.root.bind('<Control-y>', self.redo)

        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0
        self.drag_start = None
        self.pan_start = None

        self.devices = []
        self.lines = []
        self.highlighted_port = None

        self.current_project_path = None
        self.temp_dir = None

        self.bg_image_orig = None
        self.bg_image_width = 0
        self.bg_image_height = 0
        self.bg_tile_size = 512
        self.bg_tiles = []
        self.bg_tile_cache = {}

        self.selected_device_type = None
        self.stay_active = False

        # Меню
        self.menu_bar = tk.Menu(root)
        file_menu = tk.Menu(self.menu_bar, tearoff=0)
        file_menu.add_command(label="Новый", command=self.new_project)
        file_menu.add_command(label="Открыть", command=self.open_project)
        file_menu.add_command(label="Сохранить", command=self.save_project)
        file_menu.add_command(label="Сохранить как...", command=self.save_project_as)
        file_menu.add_separator()
        file_menu.add_command(label="Загрузить фон", command=self.load_background_image_dialog)
        file_menu.add_command(label="Экспорт изображения", command=self.export_image)
        file_menu.add_separator()
        file_menu.add_command(label="Выход", command=self.on_closing)
        self.menu_bar.add_cascade(label="Файл", menu=file_menu)

        settings_menu = tk.Menu(self.menu_bar, tearoff=0)
        settings_menu.add_command(label="Настройки", command=self.open_settings_window)
        self.menu_bar.add_cascade(label="Настройки", menu=settings_menu)

        scale_menu = tk.Menu(self.menu_bar, tearoff=0)
        scale_menu.add_command(label="Задать масштаб", command=self.set_scale_from_real_size)
        self.menu_bar.add_cascade(label="Масштаб", menu=scale_menu)

        root.config(menu=self.menu_bar)

        # Основной контейнер
        main_frame = tk.Frame(root)
        main_frame.pack(fill=tk.BOTH, expand=True)

        # Левая панель
        left_panel = tk.Frame(main_frame, width=160, bg="#f0f0f0", relief=tk.RAISED, bd=2)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)
        left_panel.pack_propagate(False)

        left_canvas = tk.Canvas(left_panel, bg="#f0f0f0", highlightthickness=0)
        left_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        inner_frame = tk.Frame(left_canvas, bg="#f0f0f0")
        left_canvas.create_window((0, 0), window=inner_frame, anchor="nw", width=140)

        def configure_inner_frame(event):
            left_canvas.configure(scrollregion=left_canvas.bbox("all"))

        inner_frame.bind("<Configure>", configure_inner_frame)

        def on_mousewheel_panel(event):
            left_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        left_canvas.bind("<MouseWheel>", on_mousewheel_panel)
        left_canvas.bind("<Button-4>", lambda e: left_canvas.yview_scroll(-1, "units"))
        left_canvas.bind("<Button-5>", lambda e: left_canvas.yview_scroll(1, "units"))

        # Рамка для переключателей режимов
        mode_frame = tk.Frame(inner_frame, bg="#f0f0f0")
        mode_frame.pack(fill=tk.X, pady=5)

        tk.Label(mode_frame, text="Режимы", font=("Arial", 10, "bold"), bg="#f0f0f0").pack()

        btn_devices = tk.Button(mode_frame, text="Устройства", bg="#d0d0d0", width=12,
                                command=self.toggle_devices_panel)
        btn_devices.pack(pady=2)

        btn_metrics = tk.Button(mode_frame, text="Метрики", bg="#d0d0d0", width=12,
                                command=self.toggle_metrics_panel)
        btn_metrics.pack(pady=2)

        btn_delete = tk.Button(mode_frame, text="Удаление", bg="#d0d0d0", width=12,
                               command=self.toggle_delete_panel)
        btn_delete.pack(pady=2)

        # Панели
        self.devices_panel = tk.Frame(inner_frame, bg="#f0f0f0")
        self.delete_panel = tk.Frame(inner_frame, bg="#f0f0f0")
        self.metrics_panel = tk.Frame(inner_frame, bg="#f0f0f0")

        self.populate_metrics_panel()
        self.populate_devices_panel()
        self.populate_delete_panel()

        self.exit_btn = tk.Button(inner_frame, text="Выход", bg="#ffcccc", width=12,
                                  command=self.exit_current_mode)

        # Панель масштаба
        zoom_frame = tk.Frame(inner_frame, bg="#f0f0f0")
        zoom_frame.pack(fill=tk.X, padx=5, pady=10)
        tk.Label(zoom_frame, text="Масштаб:", bg="#f0f0f0").pack()
        self.zoom_scale = tk.Scale(zoom_frame, from_=10, to=500, orient=tk.HORIZONTAL,
                                   command=self.on_zoom_scale, length=120)
        self.zoom_scale.set(100)
        self.zoom_scale.pack()
        self.zoom_entry = tk.Entry(zoom_frame, width=6)
        self.zoom_entry.insert(0, "100")
        self.zoom_entry.pack(pady=2)
        self.zoom_entry.bind("<Return>", lambda e: self.apply_zoom_from_entry())
        self.zoom_label = tk.Label(zoom_frame, text="%", bg="#f0f0f0")
        self.zoom_label.pack()

        # Холст
        right_frame = tk.Frame(main_frame)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(right_frame, width=800, height=600, bg='white', cursor='cross')
        self.canvas.pack(fill=tk.BOTH, expand=True)

        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Button-1>", self.on_left_click)
        self.canvas.bind("<B1-Motion>", self.on_left_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_left_release)
        self.canvas.bind("<Button-3>", self.on_right_click)
        self.canvas.bind("<B3-Motion>", self.on_right_drag)
        self.canvas.bind("<MouseWheel>", self.on_mousewheel)
        self.canvas.bind("<Control-Button-4>", self.on_mousewheel)
        self.canvas.bind("<Control-Button-5>", self.on_mousewheel)

        self.dragging_device = None
        self.drag_offset = (0, 0)
        self.clicked_port = None
        self.drag_start_pos = (0, 0)

        self._pending_port = None
        self._drag_started = False

        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

        self.after_id = None
        self.schedule_refresh()
        self.redraw()

    # ---------- Координаты и поиск ----------
    def count_node_connections(self, node_dev):
        if not node_dev.is_node or not node_dev.ports:
            return 0
        port = node_dev.ports[0]
        count = 0
        for line in self.lines:
            if line['port1'] == port or line['port2'] == port:
                count += 1
        return count

    def to_canvas(self, x, y):
        return x * self.scale + self.offset_x, y * self.scale + self.offset_y

    def to_logic(self, cx, cy):
        return (cx - self.offset_x) / self.scale, (cy - self.offset_y) / self.scale

    def find_port_at(self, cx, cy, threshold=None):
        if threshold is None:
            port_radius = app_settings.settings.get("port_radius", 5)
            threshold = port_radius * self.scale + 3  # чуть больше радиуса
        for dev in self.devices:
            for p in dev.ports:
                px, py = p.get_abs_pos()
                px = px * self.scale + self.offset_x
                py = py * self.scale + self.offset_y
                if (cx - px) ** 2 + (cy - py) ** 2 <= threshold ** 2:
                    return p
        return None

    def populate_devices_panel(self):
        """Создаёт кнопки устройств внутри self.devices_panel"""
        for widget in self.devices_panel.winfo_children():
            widget.destroy()
        tk.Label(self.devices_panel, text="Устройства", font=("Arial", 10, "bold"), bg="#f0f0f0").pack(pady=5)
        device_types = [
            ('коммутатор', 'Коммутатор'),
            ('роутер', 'Роутер'),
            ('сервер', 'Сервер'),
            ('камера', 'Камера'),
            ('компьютер', 'Компьютер'),
            ('кросс', 'Кросс'),
            ('муфта', 'Муфта'),
            ('узел', 'Узел'),
            ('принтер', 'Принтер'),
            ('переход_вверх', 'Переход ↑'),
            ('переход_вниз', 'Переход ↓'),
            ('транзит', 'Транзит')
        ]
        for dtype, label in device_types:
            stay = (dtype == 'узел')  # узел остаётся активным
            btn = tk.Button(self.devices_panel, text=label, bg="#e0e0e0",
                            command=lambda t=dtype, s=stay: self.set_device_type(t, s))
            btn.pack(fill=tk.X, padx=5, pady=2)
        # Кнопка для сброса выбора (или выбора через меню)
        tk.Button(self.devices_panel, text="Выбрать (меню)", bg="#d0d0d0",
                  command=lambda: self.set_device_type(None)).pack(fill=tk.X, padx=5, pady=2)

    def populate_delete_panel(self):
        """Создаёт кнопки инструментов удаления внутри self.delete_panel"""
        for widget in self.delete_panel.winfo_children():
            widget.destroy()
        tk.Label(self.delete_panel, text="Инструменты удаления", font=("Arial", 10, "bold"), bg="#f0f0f0").pack(pady=5)
        self.btn_select = tk.Button(self.delete_panel, text="Выбрать", bg="#d0d0d0",
                                    command=lambda: self.set_tool_mode('select'))
        self.btn_select.pack(fill=tk.X, padx=5, pady=2)
        self.btn_delete = tk.Button(self.delete_panel, text="Удалить", bg="#ffcccc",
                                    command=lambda: self.set_tool_mode('delete'))
        self.btn_delete.pack(fill=tk.X, padx=5, pady=2)
        self.btn_delete_area = tk.Button(self.delete_panel, text="Удалить область", bg="#ffaaaa",
                                         command=lambda: self.set_tool_mode('delete_area'))
        self.btn_delete_area.pack(fill=tk.X, padx=5, pady=2)

    def toggle_devices_panel(self):
        """Показать/скрыть панель устройств, скрывая панель удаления"""
        if self.devices_panel.winfo_ismapped():
            self.devices_panel.pack_forget()
            self.exit_btn.pack_forget()
            self.selected_device_type = None
            self.root.title("Сетевой редактор")
        else:
            # Если панель удаления видна, скрываем её
            if self.delete_panel.winfo_ismapped():
                self.delete_panel.pack_forget()
            self.devices_panel.pack(fill=tk.X, padx=5, pady=5)
            self.exit_btn.pack(fill=tk.X, padx=5, pady=2)
            self.tool_mode = 'select'
            self.root.title("Сетевой редактор — режим: устройства")

    def toggle_delete_panel(self):
        """Показать/скрыть панель удаления, скрывая панель устройств"""
        if self.delete_panel.winfo_ismapped():
            self.delete_panel.pack_forget()
            self.exit_btn.pack_forget()
            self.tool_mode = 'select'
            self.root.title("Сетевой редактор")
        else:
            if self.devices_panel.winfo_ismapped():
                self.devices_panel.pack_forget()
            self.delete_panel.pack(fill=tk.X, padx=5, pady=5)
            self.exit_btn.pack(fill=tk.X, padx=5, pady=2)
            self.selected_device_type = None
            self.root.title("Сетевой редактор — режим: удаление")

    def toggle_fullscreen(self, event=None):
        """Переключить полноэкранный режим"""
        is_fullscreen = self.root.attributes('-fullscreen')
        self.root.attributes('-fullscreen', not is_fullscreen)
        # Если включили – скрываем меню (опционально)
        if not is_fullscreen:
            self.root.attributes('-fullscreen', True)
            self.menu_bar.entryconfig("Файл", state="normal")  # можно оставить меню видимым
            self.menu_bar.entryconfig("Настройки", state="normal")
        else:
            self.root.attributes('-fullscreen', False)
            # меню и так видно в оконном режиме

    def exit_fullscreen(self, event=None):
        """Выйти из полноэкранного режима (по Esc)"""
        if self.root.attributes('-fullscreen'):
            self.root.attributes('-fullscreen', False)

    def exit_current_mode(self):
        if self.devices_panel.winfo_ismapped():
            self.devices_panel.pack_forget()
            self.selected_device_type = None
        if self.delete_panel.winfo_ismapped():
            self.delete_panel.pack_forget()
            self.tool_mode = 'select'
        if self.metrics_panel.winfo_ismapped():
            self.metrics_panel.pack_forget()
            self.metric_mode = None
            self.metric_tool_active = False
        self.exit_btn.pack_forget()
        self.root.title("Сетевой редактор")

    def find_device_at(self, cx, cy):
        for dev in self.devices:
            if dev.is_node:
                if len(dev.ports) > 0:
                    p = dev.ports[0]
                    px, py = p.get_abs_pos()
                    px = px * self.scale + self.offset_x
                    py = py * self.scale + self.offset_y
                    node_radius = app_settings.settings.get("node_radius", 4)
                    if (cx - px) ** 2 + (cy - py) ** 2 <= (node_radius * self.scale + 4) ** 2:
                        return dev
                continue
            x1 = dev.x * self.scale + self.offset_x - dev.width/2 * self.scale
            y1 = dev.y * self.scale + self.offset_y - dev.height/2 * self.scale
            x2 = dev.x * self.scale + self.offset_x + dev.width/2 * self.scale
            y2 = dev.y * self.scale + self.offset_y + dev.height/2 * self.scale
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                return dev
        return None

    def find_line_at(self, cx, cy, threshold=10):
        for idx, line in enumerate(self.lines):
            p1 = line['port1']
            p2 = line['port2']
            x1, y1 = p1.get_abs_pos()
            x2, y2 = p2.get_abs_pos()
            x1 = x1 * self.scale + self.offset_x
            y1 = y1 * self.scale + self.offset_y
            x2 = x2 * self.scale + self.offset_x
            y2 = y2 * self.scale + self.offset_y
            dx = x2 - x1
            dy = y2 - y1
            length = math.hypot(dx, dy)
            if length == 0:
                continue
            t = ((cx - x1)*dx + (cy - y1)*dy) / (dx*dx + dy*dy)
            t = max(0, min(1, t))
            proj_x = x1 + t*dx
            proj_y = y1 + t*dy
            if math.hypot(cx - proj_x, cy - proj_y) <= threshold:
                return idx
        return None

    def find_label_at(self, cx, cy, threshold=20):
        for idx, line in enumerate(self.lines):
            if not line.get('label', ''):
                continue
            p1 = line['port1']
            p2 = line['port2']
            x1, y1 = p1.get_abs_pos()
            x2, y2 = p2.get_abs_pos()
            x1 = x1 * self.scale + self.offset_x
            y1 = y1 * self.scale + self.offset_y
            x2 = x2 * self.scale + self.offset_x
            y2 = y2 * self.scale + self.offset_y
            mx, my = (x1+x2)/2, (y1+y2)/2
            if (cx - mx) ** 2 + (cy - my) ** 2 <= threshold ** 2:
                return idx
        return None

    # ---------- Проект ----------
    def new_project(self):
        if self.devices or self.lines:
            if not messagebox.askyesno("Новый проект", "Создать новый проект без сохранения текущего?"):
                return
        self.clear_project()
        self.current_project_path = None
        self.bg_image_orig = None
        self.bg_tiles.clear()
        self.bg_tile_cache.clear()
        self.redraw()

    def clear_project(self):
        self.devices.clear()
        self.lines.clear()
        self.highlighted_port = None
        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0
        self.zoom_scale.set(100)
        self.zoom_entry.delete(0, tk.END)
        self.zoom_entry.insert(0, "100")
        self.zoom_label.config(text="100%")
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)
            self.temp_dir = None

    def open_project(self):
        zip_path = filedialog.askopenfilename(
            title="Открыть проект",
            filetypes=[("ZIP файлы", "*.zip"), ("Все файлы", "*.*")]
        )
        if not zip_path:
            return
        temp_dir = tempfile.mkdtemp()
        try:
            with zipfile.ZipFile(zip_path, 'r') as zf:
                zf.extractall(temp_dir)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось распаковать архив: {e}")
            shutil.rmtree(temp_dir)
            return

        image_files = [f for f in os.listdir(temp_dir) if
                       f.startswith("background.") and f.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif'))]
        if image_files:
            img_path = os.path.join(temp_dir, image_files[0])
            try:
                self.load_background_image(img_path)
            except Exception as e:
                messagebox.showwarning("Предупреждение", f"Не удалось загрузить изображение: {e}")
        else:
            self.bg_image_orig = None

        db_files = [f for f in os.listdir(temp_dir) if f.endswith('.sqlite')]
        if not db_files:
            messagebox.showerror("Ошибка", "В архиве нет файла базы данных")
            shutil.rmtree(temp_dir)
            return
        db_path = os.path.join(temp_dir, db_files[0])
        try:
            self.load_from_db(db_path)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка загрузки данных: {e}")
            shutil.rmtree(temp_dir)
            return

        settings_file = os.path.join(temp_dir, "project_settings.json")
        if os.path.exists(settings_file):
            if messagebox.askyesno("Импорт настроек", "Обнаружены настройки проекта. Импортировать их?"):
                try:
                    import json
                    with open(settings_file, 'r', encoding='utf-8') as f:
                        project_settings = json.load(f)
                    app_settings.settings = project_settings
                    app_settings.save_settings(project_settings)
                    # Обновляем локальные переменные сетки
                    self.grid_enabled = app_settings.settings.get("grid_enabled", True)
                    self.grid_size = app_settings.settings.get("grid_size", 20)
                    messagebox.showinfo("Успех", "Настройки импортированы")
                except Exception as e:
                    messagebox.showerror("Ошибка", f"Не удалось импортировать настройки: {e}")

        self.current_project_path = zip_path
        self.temp_dir = temp_dir
        self.redraw()
        messagebox.showinfo("Успех", "Проект открыт")

    def save_project(self):
        if self.current_project_path:
            self.save_to_zip(self.current_project_path)
        else:
            self.save_project_as()

    def save_project_as(self):
        zip_path = filedialog.asksaveasfilename(
            title="Сохранить проект как",
            defaultextension=".zip",
            filetypes=[("ZIP файлы", "*.zip")]
        )
        if not zip_path:
            return
        self.save_to_zip(zip_path)
        self.current_project_path = zip_path

    def save_to_zip(self, zip_path):
        temp_dir = tempfile.mkdtemp()
        try:
            if self.bg_image_orig:
                bg_path = os.path.join(temp_dir, "background.png")
                self.bg_image_orig.save(bg_path, "PNG")
            else:
                bg_path = os.path.join(temp_dir, "background.png")
                blank = Image.new('RGB', (800, 600), color='white')
                blank.save(bg_path, 'PNG')
            db_path = os.path.join(temp_dir, "project.sqlite")
            self.save_to_db(db_path)

            settings_path = os.path.join(temp_dir, "project_settings.json")
            app_settings.save_settings_to_file(settings_path, app_settings.settings)

            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_STORED) as zf:
                for root_dir, dirs, files in os.walk(temp_dir):
                    for file in files:
                        full_path = os.path.join(root_dir, file)
                        arc_name = os.path.relpath(full_path, temp_dir)
                        zf.write(full_path, arc_name)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка сохранения: {e}")
        finally:
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir)

    def save_to_db(self, db_path):
        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        # Создаём таблицу devices со всеми нужными колонками
        c.execute('''CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            x REAL, y REAL, type TEXT, num_ports INTEGER,
            angle INTEGER, custom_name TEXT, width REAL, height REAL, is_node INTEGER,
            user_width REAL, user_height REAL, user_rows INTEGER, user_gap REAL, user_port_radius REAL
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS ports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id INTEGER,
            x REAL, y REAL, name TEXT,
            FOREIGN KEY(device_id) REFERENCES devices(id)
        )''')
        c.execute('''CREATE TABLE IF NOT EXISTS lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            port1_id INTEGER, port2_id INTEGER,
            color TEXT, dash TEXT, label TEXT,
            FOREIGN KEY(port1_id) REFERENCES ports(id),
            FOREIGN KEY(port2_id) REFERENCES ports(id)
        )''')

        for dev in self.devices:
            c.execute("""INSERT INTO devices 
                (x, y, type, num_ports, angle, custom_name, width, height, is_node,
                 user_width, user_height, user_rows, user_gap, user_port_radius)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (dev.x, dev.y, dev.type, dev.num_ports, dev.angle, dev.custom_name,
                       dev.width, dev.height, 1 if dev.is_node else 0,
                       dev.user_width, dev.user_height, dev.user_rows, dev.user_gap, dev.user_port_radius))
            dev_id = c.lastrowid
            for port in dev.ports:
                c.execute("INSERT INTO ports (device_id, x, y, name) VALUES (?,?,?,?)",
                          (dev_id, port.x, port.y, port.name))
                port_id = c.lastrowid
                port.db_id = port_id

        port_to_id = {}
        for dev in self.devices:
            for port in dev.ports:
                if hasattr(port, 'db_id'):
                    port_to_id[port] = port.db_id

        for line in self.lines:
            p1 = line['port1']
            p2 = line['port2']
            if p1 in port_to_id and p2 in port_to_id:
                c.execute("INSERT INTO lines (port1_id, port2_id, color, dash, label) VALUES (?,?,?,?,?)",
                          (port_to_id[p1], port_to_id[p2], line.get('color', 'blue'),
                           str(line.get('dash', None)), line.get('label', '')))

        conn.commit()
        conn.close()

    def load_from_db(self, db_path):
        self.devices.clear()
        self.lines.clear()
        self.highlighted_port = None

        conn = sqlite3.connect(db_path)
        c = conn.cursor()

        # Проверяем, есть ли нужные колонки
        c.execute("PRAGMA table_info(devices)")
        columns = [col[1] for col in c.fetchall()]

        # Если колонок user_* нет – добавляем их (но в save_to_db они уже создаются)
        if 'user_width' not in columns:
            # Если нет, то загружаем без них и подставляем значения по умолчанию
            devices_data = c.execute(
                "SELECT id, x, y, type, num_ports, angle, custom_name, width, height, is_node FROM devices").fetchall()
            # Дополняем кортежи значениями None для user_*
            devices_data = [row + (None, None, None, None, None) for row in devices_data]
        else:
            devices_data = c.execute("""SELECT id, x, y, type, num_ports, angle, custom_name, width, height, is_node,
                                        user_width, user_height, user_rows, user_gap, user_port_radius
                                        FROM devices""").fetchall()

        for row in devices_data:
            # row: id, x, y, type, num_ports, angle, custom_name, width, height, is_node,
            #       user_width, user_height, user_rows, user_gap, user_port_radius
            dev_id, x, y, typ, num_ports, angle, custom_name, width, height, is_node, \
                user_width, user_height, user_rows, user_gap, user_port_radius = row

            dev = Device(x, y, typ, num_ports)
            dev.angle = angle
            dev.custom_name = custom_name or ''
            dev.is_node = bool(is_node)

            # Восстанавливаем основные размеры
            dev.width = width if width is not None else 80
            dev.height = height if height is not None else 40

            # Восстанавливаем пользовательские параметры, если они есть, иначе подставляем основные
            dev.user_width = user_width if user_width is not None else dev.width
            dev.user_height = user_height if user_height is not None else dev.height
            dev.user_rows = user_rows
            dev.user_gap = user_gap
            dev.user_port_radius = user_port_radius

            if dev.is_node:
                dev.width = 0
                dev.height = 0
                dev.user_width = 0
                dev.user_height = 0

            # Пересоздаём порты с новыми параметрами
            dev.update_ports()
            self.devices.append(dev)
            dev.db_id = dev_id

        # Загрузка портов
        ports_data = c.execute("SELECT id, device_id, x, y, name FROM ports").fetchall()
        port_db_to_obj = {}
        for row in ports_data:
            port_id, dev_id, x, y, name = row
            for dev in self.devices:
                if hasattr(dev, 'db_id') and dev.db_id == dev_id:
                    for p in dev.ports:
                        if abs(p.x - x) < 0.001 and abs(p.y - y) < 0.001 and p.name == name:
                            port_db_to_obj[port_id] = p
                            p.db_id = port_id
                            break
                    break

        # Загрузка линий
        lines_data = c.execute("SELECT id, port1_id, port2_id, color, dash, label FROM lines").fetchall()
        for row in lines_data:
            line_id, p1_id, p2_id, color, dash_str, label = row
            if p1_id in port_db_to_obj and p2_id in port_db_to_obj:
                p1 = port_db_to_obj[p1_id]
                p2 = port_db_to_obj[p2_id]
                dash = None if dash_str == 'None' else eval(dash_str) if dash_str else None
                self.lines.append({
                    'port1': p1,
                    'port2': p2,
                    'color': color,
                    'dash': dash,
                    'label': label or ''
                })

        conn.close()
        self.redraw()

    def export_image(self):
        file_path = filedialog.asksaveasfilename(
            title="Сохранить изображение",
            defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg"), ("BMP", "*.bmp")]
        )
        if file_path:
            x = self.canvas.winfo_rootx()
            y = self.canvas.winfo_rooty()
            w = self.canvas.winfo_width()
            h = self.canvas.winfo_height()
            img = ImageGrab.grab((x, y, x+w, y+h))
            img.save(file_path)
            messagebox.showinfo("Успех", "Изображение сохранено")

    def load_background_image_dialog(self):
        file_path = filedialog.askopenfilename(
            title="Выберите изображение для фона",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.bmp *.gif")]
        )
        if file_path:
            self.load_background_image(file_path)

    def load_background_image(self, img_path):
        try:
            self.bg_image_orig = Image.open(img_path)
            self.bg_image_width, self.bg_image_height = self.bg_image_orig.size
            self.bg_tiles.clear()
            self.bg_tile_cache.clear()
            cols = (self.bg_image_width + self.bg_tile_size - 1) // self.bg_tile_size
            rows = (self.bg_image_height + self.bg_tile_size - 1) // self.bg_tile_size
            for row in range(rows):
                for col in range(cols):
                    x0 = col * self.bg_tile_size
                    y0 = row * self.bg_tile_size
                    x1 = min(x0 + self.bg_tile_size, self.bg_image_width)
                    y1 = min(y0 + self.bg_tile_size, self.bg_image_height)
                    if x1 < self.bg_image_width:
                        x1 += 1
                    if y1 < self.bg_image_height:
                        y1 += 1
                    tile = self.bg_image_orig.crop((x0, y0, x1, y1))
                    self.bg_tiles.append((col, row, tile, x0, y0, x1, y1))
            self.redraw()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить изображение: {e}")

    # ---------- Отрисовка ----------
    def set_scale_from_real_size(self):
        """Калибровка масштаба по существующей линейке: пользователь вводит реальную длину в см, программа берёт логическую длину линейки (не зависящую от масштаба)."""
        from tkinter import simpledialog
        if not self.metric_ruler:
            messagebox.showwarning("Предупреждение", "Сначала создайте линейку на холсте.")
            return

        real_cm_str = simpledialog.askstring("Калибровка масштаба",
                                             "Введите реальную длину в сантиметрах (например, 1130):", parent=self.root)
        if not real_cm_str:
            return
        try:
            real_cm = float(real_cm_str.replace(',', '.'))
            if real_cm <= 0:
                messagebox.showerror("Ошибка", "Длина должна быть положительной")
                return
        except:
            messagebox.showerror("Ошибка", "Введите число")
            return

        # Получаем логическую длину линейки (не зависит от масштаба)
        nodes = self.metric_ruler['nodes']
        if len(nodes) != 2:
            messagebox.showerror("Ошибка", "Линейка должна иметь два узла")
            return
        p1 = nodes[0].ports[0]
        p2 = nodes[1].ports[0]
        x1, y1 = p1.get_abs_pos()
        x2, y2 = p2.get_abs_pos()
        length_logic = math.hypot(x2 - x1, y2 - y1)  # логическая длина (при 100% масштабе она равна экранной)

        if length_logic <= 0:
            messagebox.showerror("Ошибка", "Линейка имеет нулевую длину")
            return

        # Вычисляем новый ruler_pixels (пикселей на 1 метр) – используем логическую длину
        ruler_px = (length_logic * 100) / real_cm
        if ruler_px <= 0:
            messagebox.showerror("Ошибка", "Получилось некорректное значение")
            return

        # Сохраняем в настройки
        app_settings.settings["ruler_pixels"] = ruler_px
        app_settings.save_settings(app_settings.settings)
        self.ruler_px_per_meter = ruler_px
        # Обновляем ruler_data, чтобы подпись линейки использовала логическую длину
        self.ruler_data = (length_logic, 100)

        # Обновляем все метрики
        self.update_metric_labels()
        self.redraw()
        messagebox.showinfo("Успех",
                            f"Масштаб откалиброван: {ruler_px:.2f} пикселей на метр.\nЛинейка: {length_logic:.0f} px = {real_cm:.1f} см.")

    def copy_line_color(self, lidx):
        """Скопировать цвет линии для использования при создании новых линий"""
        color = self.lines[lidx].get('color', 'blue')
        self.copied_line_color = color
        messagebox.showinfo("Успех", f"Цвет скопирован: {color}")

    def redraw(self):
        self.canvas.delete("line", "device", "device_text", "port", "port_text", "label", "bg", "grid", "metric_line",
                           "metric_node", "metric_label")

        if self.grid_enabled:
            self.draw_grid()

        if self.bg_image_orig:
            canvas_w = self.canvas.winfo_width()
            canvas_h = self.canvas.winfo_height()
            if canvas_w > 0 and canvas_h > 0:
                x0_logic = -self.offset_x / self.scale
                y0_logic = -self.offset_y / self.scale
                x1_logic = (canvas_w - self.offset_x) / self.scale
                y1_logic = (canvas_h - self.offset_y) / self.scale
                img_left = -self.bg_image_width / 2
                img_top = -self.bg_image_height / 2
                for col, row, tile, x0, y0, x1, y1 in self.bg_tiles:
                    tile_world_x0 = img_left + x0
                    tile_world_y0 = img_top + y0
                    tile_world_x1 = img_left + x1
                    tile_world_y1 = img_top + y1
                    if (tile_world_x0 < x1_logic and tile_world_x1 > x0_logic and
                            tile_world_y0 < y1_logic and tile_world_y1 > y0_logic):
                        key = (col, row, round(self.scale, 2))
                        if key not in self.bg_tile_cache:
                            overlap = 0.5
                            tile_w = (x1 - x0) * self.scale + overlap
                            tile_h = (y1 - y0) * self.scale + overlap
                            if tile_w > 1 and tile_h > 1:
                                resized = tile.resize((int(tile_w), int(tile_h)), Image.Resampling.LANCZOS)
                                self.bg_tile_cache[key] = ImageTk.PhotoImage(resized)
                            else:
                                self.bg_tile_cache[key] = None
                        photo = self.bg_tile_cache.get(key)
                        if photo:
                            canvas_x = tile_world_x0 * self.scale + self.offset_x
                            canvas_y = tile_world_y0 * self.scale + self.offset_y
                            self.canvas.create_image(canvas_x, canvas_y, anchor="nw", image=photo, tags="bg")

        # ---------- СНАЧАЛА ОБЫЧНЫЕ УСТРОЙСТВА ----------
        for dev in self.devices:
            dev.draw(self.canvas, self.scale, self.offset_x, self.offset_y)

        for dev in self.devices:
            for p in dev.ports:
                if p.canvas_items:
                    if p == self.highlighted_port:
                        self.canvas.itemconfig(p.canvas_items[0], outline='red', width=3)
                    else:
                        self.canvas.itemconfig(p.canvas_items[0], outline='black', width=2)

        # ---------- ПОТОМ ОБЫЧНЫЕ ЛИНИИ (ПОВЕРХ УСТРОЙСТВ) ----------
        tube_threshold = app_settings.settings.get("tube_threshold", 0.5)
        line_width = app_settings.settings.get("line_width", 2)
        line_label_size = app_settings.settings.get("line_label_size", 8)
        # Расстояние между линиями трубы (множитель для offset)
        tube_gap = app_settings.settings.get("tube_line_width", 3)   # по умолчанию 3 (как было)

        for line in self.lines:
            p1 = line['port1']
            p2 = line['port2']
            x1, y1 = p1.get_abs_pos()
            x2, y2 = p2.get_abs_pos()
            x1 = x1 * self.scale + self.offset_x
            y1 = y1 * self.scale + self.offset_y
            x2 = x2 * self.scale + self.offset_x
            y2 = y2 * self.scale + self.offset_y
            color = line.get('color', 'blue')
            dash = line.get('dash', None)
            label = line.get('label', '')
            if self.scale > tube_threshold and label:
                dx = x2 - x1
                dy = y2 - y1
                length = math.hypot(dx, dy)
                if length > 0:
                    # Используем tube_gap для расчета смещения
                    offset = tube_gap * self.scale
                    nx = -dy / length * offset
                    ny = dx / length * offset
                    # Рисуем две линии с общей толщиной line_width
                    self.canvas.create_line(x1 + nx, y1 + ny, x2 + nx, y2 + ny,
                                            fill=color, width=line_width, dash=dash if dash else (),
                                            capstyle=tk.ROUND, joinstyle=tk.ROUND,
                                            tags="line")
                    self.canvas.create_line(x1 - nx, y1 - ny, x2 - nx, y2 - ny,
                                            fill=color, width=line_width, dash=dash if dash else (),
                                            capstyle=tk.ROUND, joinstyle=tk.ROUND,
                                            tags="line")
                    if label:
                        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                        font_size = max(6, int(line_label_size * self.scale))  # или отдельная настройка для текста труб
                        angle = math.degrees(math.atan2(dy, dx)) * (-1)
                        if angle > 90:
                            angle -= 180
                        elif angle < -90:
                            angle += 180
                        self.canvas.create_text(mx, my,
                                                text=label,
                                                font=("Calibri", font_size, "bold"),
                                                fill="black",
                                                angle=angle,
                                                tags="label")
                else:
                    self.canvas.create_line(x1, y1, x2, y2, fill=color, width=line_width, dash=dash if dash else (),
                                            capstyle=tk.ROUND, joinstyle=tk.ROUND,
                                            tags="line")
            else:
                # Обычная линия
                self.canvas.create_line(x1, y1, x2, y2, fill=color, width=line_width, dash=dash if dash else (),
                                        capstyle=tk.ROUND, joinstyle=tk.ROUND,
                                        tags="line")

        # ---------- В КОНЦЕ МЕТРИКИ (ПОВЕРХ ВСЕГО) ----------
        if self.show_metrics:
            metric_node_radius = app_settings.settings.get("metric_node_radius", 4) * self.scale
            metric_node_fill = app_settings.settings.get("metric_node_fill", "lightgray")
            metric_node_outline = app_settings.settings.get("metric_node_outline", "gray")
            metric_line_width = app_settings.settings.get("metric_line_width", 2)
            metric_line_color = app_settings.settings.get("metric_line_color", "gray70")

            for group_name, group in self.metric_groups.items():
                for dev in group['devices']:
                    for p in dev.ports:
                        px, py = p.get_abs_pos()
                        px = px * self.scale + self.offset_x
                        py = py * self.scale + self.offset_y
                        r = metric_node_radius
                        self.canvas.create_oval(px - r, py - r, px + r, py + r,
                                                fill=metric_node_fill, outline=metric_node_outline, width=1,
                                                tags="metric_node")
                for line in group['lines']:
                    p1, p2 = line['port1'], line['port2']
                    x1, y1 = p1.get_abs_pos()
                    x2, y2 = p2.get_abs_pos()
                    x1 = x1 * self.scale + self.offset_x
                    y1 = y1 * self.scale + self.offset_y
                    x2 = x2 * self.scale + self.offset_x
                    y2 = y2 * self.scale + self.offset_y
                    self.canvas.create_line(x1, y1, x2, y2, fill=metric_line_color, width=metric_line_width,
                                            dash=(2, 2), tags="metric_line")
                    if 'label' in line and line['label']:
                        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
                        self.canvas.create_text(mx, my, text=line['label'], font=("Times", 10, "bold"),
                                                fill="black", tags="metric_label")

            if self.metric_groups['tape']['devices'] and len(self.metric_groups['tape']['devices']) >= 2:
                total_meters = getattr(self, 'tape_total_length', 0)
                if total_meters > 0:
                    devices = self.metric_groups['tape']['devices']
                    first = devices[0]
                    last = devices[-1]
                    x1, y1 = first.ports[0].get_abs_pos()
                    x2, y2 = last.ports[0].get_abs_pos()
                    mx = (x1 + x2) / 2 * self.scale + self.offset_x
                    my = (y1 + y2) / 2 * self.scale + self.offset_y - 20
                    self.canvas.create_text(mx, my, text=f"Общая длина: {total_meters:.2f} м",
                                            font=("Times", 10, "bold"), fill="black", tags="metric_label")

    def schedule_refresh(self):
        self.after_id = self.root.after(15000, self.periodic_refresh)

    def periodic_refresh(self):
        if self.bg_image_orig is not None:
            self.bg_tile_cache.clear()
            self.redraw()
        self.schedule_refresh()

    def on_zoom_scale(self, value):
        val = int(value)
        self.apply_zoom_centered(val)

    def apply_zoom_centered(self, percent):
        new_scale = percent / 100.0
        if new_scale == self.scale:
            return
        cw = self.canvas.winfo_width() / 2
        ch = self.canvas.winfo_height() / 2
        logic_x = (cw - self.offset_x) / self.scale
        logic_y = (ch - self.offset_y) / self.scale
        self.scale = new_scale
        self.offset_x = cw - logic_x * self.scale
        self.offset_y = ch - logic_y * self.scale
        self.zoom_scale.set(percent)
        self.zoom_entry.delete(0, tk.END)
        self.zoom_entry.insert(0, str(percent))
        self.zoom_label.config(text=f"{percent}%")
        self.bg_tile_cache.clear()
        self.redraw()

    def apply_zoom_from_entry(self):
        try:
            val = int(self.zoom_entry.get())
        except ValueError:
            return
        val = max(10, min(2000, val))
        self.apply_zoom_centered(val)

    def draw_grid(self):
        canvas_w = self.canvas.winfo_width()
        canvas_h = self.canvas.winfo_height()
        if canvas_w <= 0 or canvas_h <= 0:
            return

        step = self.grid_size  # фиксированный логический шаг

        # Видимая область в логических координатах
        x0_logic = -self.offset_x / self.scale
        y0_logic = -self.offset_y / self.scale
        x1_logic = (canvas_w - self.offset_x) / self.scale
        y1_logic = (canvas_h - self.offset_y) / self.scale

        # Начало сетки от (0,0) – берём ближайшую точку, кратную step
        start_x = math.floor(x0_logic / step) * step
        start_y = math.floor(y0_logic / step) * step
        end_x = math.ceil(x1_logic / step) * step
        end_y = math.ceil(y1_logic / step) * step

        color = "lightgray"
        width = 1

        x = start_x
        while x <= end_x:
            canvas_x = x * self.scale + self.offset_x
            self.canvas.create_line(canvas_x, 0, canvas_x, canvas_h,
                                    fill=color, width=width, tags="grid")
            x += step

        y = start_y
        while y <= end_y:
            canvas_y = y * self.scale + self.offset_y
            self.canvas.create_line(0, canvas_y, canvas_w, canvas_y,
                                    fill=color, width=width, tags="grid")
            y += step

    # ---------- Обработчики событий ----------
    def push_undo(self):
        """Сохранить текущее состояние в стек отмены"""
        if self.undo_blocked:
            return
        import copy
        state = (copy.deepcopy(self.devices), copy.deepcopy(self.lines))
        self.undo_stack.append(state)
        if len(self.undo_stack) > self.max_undo:
            self.undo_stack.pop(0)
        # Очищаем стек повтора при новом действии
        self.redo_stack.clear()

    def undo(self, event=None):
        """Отменить последнее действие (Ctrl+Z)"""
        if not self.undo_stack:
            return
        # Сохраняем текущее состояние в стек повтора
        import copy
        current_state = (copy.deepcopy(self.devices), copy.deepcopy(self.lines))
        self.redo_stack.append(current_state)
        # Восстанавливаем предыдущее состояние
        self.undo_blocked = True
        devices_data, lines_data = self.undo_stack.pop()
        self.restore_state(devices_data, lines_data)
        self.undo_blocked = False
        self.redraw()

    def redo(self, event=None):
        """Повторить отменённое действие (Ctrl+Y)"""
        if not self.redo_stack:
            return
        import copy
        current_state = (copy.deepcopy(self.devices), copy.deepcopy(self.lines))
        self.undo_stack.append(current_state)
        self.undo_blocked = True
        devices_data, lines_data = self.redo_stack.pop()
        self.restore_state(devices_data, lines_data)
        self.undo_blocked = False
        self.redraw()

    def restore_state(self, devices_data, lines_data):
        """Восстановить состояние из глубоких копий"""
        self.devices = devices_data
        self.lines = lines_data
        # Сбрасываем все временные ссылки, чтобы избежать висячих объектов
        self.highlighted_port = None
        self.dragging_metric_node = None
        self.dragging_device = None
        self.clicked_port = None
        self._pending_port = None
        self._drag_started = False

    def create_device_at(self, x, y):
        menu = tk.Menu(self.root, tearoff=0)
        types = ['коммутатор', 'роутер', 'сервер', 'камера', 'компьютер', 'кросс', 'муфта', 'узел', 'принтер',
                 'переход_вверх', 'переход_вниз', 'транзит']
        for t in types:
            menu.add_command(label=t, command=lambda typ=t: self.choose_ports(typ, x, y))
        menu.post(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def choose_ports(self, dev_type, x, y):
        if dev_type in ['коммутатор', 'кросс']:
            while True:
                ports_str = simpledialog.askstring("Количество портов", "Введите количество портов (4-128):", parent=self.root)
                if ports_str is None:
                    return
                if not ports_str.isdigit():
                    messagebox.showerror("Ошибка", "Введите число")
                    continue
                num_ports = int(ports_str)
                if num_ports < 4 or num_ports > 128:
                    messagebox.showerror("Ошибка", "Количество портов должно быть от 4 до 128")
                    continue
                while True:
                    rows_str = simpledialog.askstring("Количество строк", f"Введите количество строк (делитель {num_ports}):", parent=self.root)
                    if rows_str is None:
                        return
                    if not rows_str.isdigit():
                        messagebox.showerror("Ошибка", "Введите число")
                        continue
                    rows = int(rows_str)
                    if rows < 1:
                        messagebox.showerror("Ошибка", "Количество строк должно быть >= 1")
                        continue
                    if num_ports % rows != 0:
                        messagebox.showerror("Ошибка", f"Количество портов {num_ports} не делится на {rows} строк без остатка. Попробуйте снова.")
                        continue
                    break
                self.add_device(x, y, dev_type, num_ports, rows)
                return
        else:
            self.add_device(x, y, dev_type, 0)

    def add_device(self, x, y, dev_type, num_ports, rows=None):
        dev = Device(x, y, dev_type, num_ports, rows)
        self.devices.append(dev)
        self.push_undo()  # <-- сохраняем состояние
        self.redraw()

    def set_device_type(self, dev_type, stay_active=False):
        self.selected_device_type = dev_type
        self.stay_active = stay_active
        if dev_type is None:
            self.root.title("Сетевой редактор")
        else:
            self.root.title(f"Сетевой редактор — создание {dev_type}")

    def set_tool_mode(self, mode):
        self.tool_mode = mode
        if self.area_rect:
            self.canvas.delete(self.area_rect)
            self.area_rect = None
            self.area_start = None
        if mode == 'select':
            self.canvas.config(cursor='cross')
        elif mode == 'delete':
            self.canvas.config(cursor='hand2')
        elif mode == 'delete_area':
            self.canvas.config(cursor='crosshair')
        self.root.title(f"Сетевой редактор — режим: {mode}")

    # ---------- Клики ----------
    def update_metric_lines_after_move(self, moved_node):
        """Обновить подписи линий, связанных с перемещённым узлом"""
        # Для рулетки пересчитываем длины сегментов
        for group_name, group in self.metric_groups.items():
            for line in group['lines']:
                p1 = line['port1']
                p2 = line['port2']
                if p1.device == moved_node or p2.device == moved_node:
                    if group_name == 'tape':
                        # Пересчитываем длину в пикселях
                        x1, y1 = p1.get_abs_pos()
                        x2, y2 = p2.get_abs_pos()
                        length_logic = math.hypot(x2 - x1, y2 - y1)
                        length_px = length_logic * self.scale
                        line['label'] = f"{length_px:.1f} px"
                    elif group_name == 'angle':
                        # Если перемещён узел угла, пересчитываем угол
                        # Угол хранится на второй линии (между n2 и n3)
                        # Но проще пересчитать все углы при каждом перемещении
                        self.recalculate_angle_labels()

    def update_metric_labels(self):
        """Обновить подписи всех метрик после перемещения узлов или изменения масштаба"""
        ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200)
        cm_per_pixel = 100 / ruler_px_per_meter

        # Обновляем линейку: используем фиксированную длину в пикселях
        ruler_devices = self.metric_groups['ruler']['devices']
        ruler_lines = self.metric_groups['ruler']['lines']
        if len(ruler_devices) == 2 and ruler_lines:
            # Берём исходную длину из ruler_data (она не меняется при зуме)
            fixed_px, _ = self.ruler_data
            # Пересчитываем сантиметры по текущему коэффициенту
            fixed_cm = fixed_px * cm_per_pixel
            ruler_lines[0]['label'] = f"{fixed_px:.0f} px / {fixed_cm:.1f} см"

        # Обновляем рулетку (оставляем как есть, показываем текущую длину в метрах)
        total_px = 0
        lines = self.metric_groups['tape']['lines']
        devices = self.metric_groups['tape']['devices']
        for i, line in enumerate(lines):
            p1, p2 = line['port1'], line['port2']
            x1, y1 = p1.get_abs_pos()
            x2, y2 = p2.get_abs_pos()
            length_logic = math.hypot(x2 - x1, y2 - y1)
            length_px = length_logic * self.scale
            meters = length_px / ruler_px_per_meter
            line['label'] = f"{meters:.2f} м"
            total_px += length_px
        self.tape_total_length = total_px / ruler_px_per_meter if devices else 0

        # Обновляем угол
        devices_angle = self.metric_groups['angle']['devices']
        lines_angle = self.metric_groups['angle']['lines']
        if len(devices_angle) == 3 and len(lines_angle) == 2:
            n1, n2, n3 = devices_angle[0], devices_angle[1], devices_angle[2]
            ax, ay = n1.x - n2.x, n1.y - n2.y
            bx, by = n3.x - n2.x, n3.y - n2.y
            dot = ax * bx + ay * by
            cross = ax * by - ay * bx
            angle = math.degrees(math.atan2(cross, dot))
            if angle < 0:
                angle += 360
            lines_angle[1]['label'] = f"{angle:.2f}°"

    def recalculate_angle_labels(self):
        """Пересчитать все углы в группе angle"""
        devices = self.metric_groups['angle']['devices']
        lines = self.metric_groups['angle']['lines']
        if len(devices) == 3 and len(lines) == 2:
            n1, n2, n3 = devices[0], devices[1], devices[2]
            # Проверяем, что линии соответствуют 1-2 и 2-3
            # (можно по портам, но для простоты по порядку)
            ax, ay = n1.x - n2.x, n1.y - n2.y
            bx, by = n3.x - n2.x, n3.y - n2.y
            dot = ax * bx + ay * by
            cross = ax * by - ay * bx
            angle = math.degrees(math.atan2(cross, dot))
            if angle < 0:
                angle += 360
            lines[1]['label'] = f"{angle:.2f}°"

    def populate_metrics_panel(self):
        for w in self.metrics_panel.winfo_children():
            w.destroy()
        tk.Label(self.metrics_panel, text="Метрики", font=("Arial", 10, "bold"), bg="#f0f0f0").pack(pady=5)
        btn_ruler = tk.Button(self.metrics_panel, text="Линейка", bg="#e0e0e0",
                              command=self.activate_ruler)
        btn_ruler.pack(fill=tk.X, padx=5, pady=2)
        btn_angle = tk.Button(self.metrics_panel, text="Угол", bg="#e0e0e0",
                              command=self.activate_angle)
        btn_angle.pack(fill=tk.X, padx=5, pady=2)
        btn_tape = tk.Button(self.metrics_panel, text="Рулетка", bg="#e0e0e0",
                             command=self.activate_tape)
        btn_tape.pack(fill=tk.X, padx=5, pady=2)
        btn_toggle = tk.Button(self.metrics_panel, text="Скрыть/Показать", bg="#d0d0d0",
                               command=self.toggle_metrics_visibility)
        btn_toggle.pack(fill=tk.X, padx=5, pady=2)
        btn_clear_all = tk.Button(self.metrics_panel, text="Очистить всё", bg="#ffcccc",
                                  command=lambda: self.clear_metric_tool('all'))
        btn_clear_all.pack(fill=tk.X, padx=5, pady=2)
        btn_cancel = tk.Button(self.metrics_panel, text="Отмена", bg="#ffffcc",
                               command=self.cancel_metric_tool)
        btn_cancel.pack(fill=tk.X, padx=5, pady=2)

    def cancel_metric_tool(self):
        """Отменить выбор текущего инструмента метрик"""
        self.metric_mode = None
        self.metric_tool_active = False
        self.root.title("Сетевой редактор")

    def on_left_click(self, event):
        self.clicked_port = None
        self.pan_start = None
        self._pending_port = None
        self._drag_started = False

        # --- Режим удаления ---
        if self.tool_mode == 'delete':
            dev = self.find_device_at(event.x, event.y)
            if dev:
                self.delete_device(dev)
                return
            lidx = self.find_line_at(event.x, event.y)
            if lidx is not None:
                self.delete_line(lidx)
                return
            return

        if self.tool_mode == 'delete_area':
            if self.area_rect:
                self.canvas.delete(self.area_rect)
                self.area_rect = None
            self.area_start = (event.x, event.y)
            return

        # --- Проверяем, не кликнули ли по узлу метрики (для перетаскивания) ---
        metric_node = self.find_metric_node_at(event.x, event.y)
        if metric_node:
            self.dragging_metric_node = metric_node
            cx, cy = self.to_canvas(metric_node.x, metric_node.y)
            self.drag_offset = (event.x - cx, event.y - cy)
            return

        # --- Создание метрик ---
        if self.metric_mode == 'ruler' and self.metric_tool_active:
            x, y = self.to_logic(event.x, event.y)
            if self.grid_enabled:
                step = self.grid_size
                x = round(x / step) * step
                y = round(y / step) * step
            self.ruler_center = (x, y)
            length_px, _ = self.ruler_data
            length_logic = length_px / self.scale
            node1 = Device(x - length_logic / 2, y, "узел", 0)
            node2 = Device(x + length_logic / 2, y, "узел", 0)
            self.metric_groups['ruler']['devices'] = [node1, node2]
            ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200)
            cm_per_pixel = 100 / ruler_px_per_meter
            length_cm = length_px * cm_per_pixel
            label = f"{length_px:.0f} px / {length_cm:.1f} см"
            self.metric_groups['ruler']['lines'] = [{'port1': node1.ports[0], 'port2': node2.ports[0], 'label': label}]
            self.metric_ruler = {'nodes': [node1, node2], 'line': self.metric_groups['ruler']['lines'][0]}
            self.metric_tool_active = False
            self.metric_mode = None
            self.root.title("Сетевой редактор")
            self.redraw()
            return

        if self.metric_mode == 'angle' and self.metric_tool_active:
            x, y = self.to_logic(event.x, event.y)
            node = Device(x, y, "узел", 0)
            self.angle_nodes.append(node)
            self.metric_groups['angle']['devices'].append(node)
            if len(self.angle_nodes) == 3:
                n1, n2, n3 = self.angle_nodes
                self.metric_groups['angle']['lines'].append({'port1': n1.ports[0], 'port2': n2.ports[0], 'label': ''})
                self.metric_groups['angle']['lines'].append({'port1': n2.ports[0], 'port2': n3.ports[0], 'label': ''})
                # Вычисляем угол
                ax, ay = n1.x - n2.x, n1.y - n2.y
                bx, by = n3.x - n2.x, n3.y - n2.y
                dot = ax * bx + ay * by
                cross = ax * by - ay * bx
                angle = math.degrees(math.atan2(cross, dot))
                if angle < 0:
                    angle += 360
                self.metric_groups['angle']['lines'][1]['label'] = f"{angle:.2f}°"
                self.metric_tool_active = False
                self.metric_mode = None
                self.root.title("Сетевой редактор")
            self.redraw()
            return

        if self.metric_mode == 'tape' and self.metric_tool_active:
            x, y = self.to_logic(event.x, event.y)
            # Привязка к сетке
            if self.grid_enabled:
                step = self.grid_size
                x = round(x / step) * step
                y = round(y / step) * step
            node = Device(x, y, "узел", 0)
            self.tape_nodes.append(node)
            self.metric_groups['tape']['devices'].append(node)
            if len(self.tape_nodes) >= 2:
                prev = self.tape_nodes[-2]
                curr = self.tape_nodes[-1]
                length_logic = math.hypot(curr.x - prev.x, curr.y - prev.y)
                length_px = length_logic * self.scale
                # Пересчёт в метры
                meters = length_px / self.ruler_px_per_meter
                label = f"{meters:.2f} м"
                self.metric_groups['tape']['lines'].append(
                    {'port1': prev.ports[0], 'port2': curr.ports[0], 'label': label})
                # Обновляем общую длину
                self.update_total_tape_length()
                self.redraw()
            return

        # --- Обычные порты ---
        port = self.find_port_at(event.x, event.y)
        if port:
            self._pending_port = port
            if self.highlighted_port and self.highlighted_port != port:
                exists = False
                for line in self.lines:
                    if (line['port1'] == self.highlighted_port and line['port2'] == port) or \
                            (line['port1'] == port and line['port2'] == self.highlighted_port):
                        exists = True
                        break
                if not exists:
                    # Проверка ограничений для узлов
                    port1 = self.highlighted_port
                    port2 = port
                    if port1.device.is_node and self.count_node_connections(port1.device) >= 4:
                        messagebox.showwarning("Ограничение", "У узла не может быть больше 4 подключений")
                        self.highlighted_port = None
                        self._pending_port = None
                        self.redraw()
                        return
                    if port2.device.is_node and self.count_node_connections(port2.device) >= 4:
                        messagebox.showwarning("Ограничение", "У узла не может быть больше 4 подключений")
                        self.highlighted_port = None
                        self._pending_port = None
                        self.redraw()
                        return
                    self.lines.append({'port1': self.highlighted_port, 'port2': port,
                                       'color': self.copied_line_color, 'dash': None, 'label': ''})
                    self.push_undo()
                self.highlighted_port = None
                self._pending_port = None
                self.redraw()
                return
            else:
                if self.highlighted_port == port:
                    self.highlighted_port = None
                    self._pending_port = None
                    self.redraw()
                    return
                self.clicked_port = port
                return

        # --- Обычные устройства ---
        dev = self.find_device_at(event.x, event.y)
        if dev:
            self.dragging_device = dev
            cx, cy = self.to_canvas(dev.x, dev.y)
            self.drag_offset = (event.x - cx, event.y - cy)
            return

        # --- Создание устройств ---
        if self.selected_device_type is not None:
            x, y = self.to_logic(event.x, event.y)
            dev_type = self.selected_device_type
            if dev_type in ['коммутатор', 'кросс']:
                while True:
                    ports_str = simpledialog.askstring("Количество портов", "Введите количество портов (4-128):",
                                                       parent=self.root)
                    if ports_str is None:
                        return
                    if not ports_str.isdigit():
                        messagebox.showerror("Ошибка", "Введите число")
                        continue
                    num_ports = int(ports_str)
                    if num_ports < 4 or num_ports > 128:
                        messagebox.showerror("Ошибка", "Количество портов должно быть от 4 до 128")
                        continue
                    while True:
                        rows_str = simpledialog.askstring("Количество строк",
                                                          f"Введите количество строк (делитель {num_ports}):",
                                                          parent=self.root)
                        if rows_str is None:
                            return
                        if not rows_str.isdigit():
                            messagebox.showerror("Ошибка", "Введите число")
                            continue
                        rows = int(rows_str)
                        if rows < 1:
                            messagebox.showerror("Ошибка", "Количество строк должно быть >= 1")
                            continue
                        if num_ports % rows != 0:
                            messagebox.showerror("Ошибка",
                                                 f"Количество портов {num_ports} не делится на {rows} строк без остатка. Попробуйте снова.")
                            continue
                        break
                    self.add_device(x, y, dev_type, num_ports, rows)
                    if not self.stay_active:
                        self.selected_device_type = None
                        self.root.title("Сетевой редактор")
                    return
            else:
                self.add_device(x, y, dev_type, 0)
                if not self.stay_active:
                    self.selected_device_type = None
                    self.root.title("Сетевой редактор")
                return

        self.pan_start = (event.x, event.y)

    def on_left_drag(self, event):
        if self.tool_mode == 'delete_area' and self.area_start:
            x0, y0 = self.area_start
            x1, y1 = event.x, event.y
            if self.area_rect:
                self.canvas.coords(self.area_rect, x0, y0, x1, y1)
            else:
                self.area_rect = self.canvas.create_rectangle(x0, y0, x1, y1,
                                                              outline='red', dash=(4, 4), width=2)
            return

        if self.tool_mode != 'select':
            return

        # --- Перетаскивание узлов метрик ---
        if hasattr(self, 'dragging_metric_node') and self.dragging_metric_node:
            new_cx = event.x - self.drag_offset[0]
            new_cy = event.y - self.drag_offset[1]
            new_x, new_y = self.to_logic(new_cx, new_cy)
            self.dragging_metric_node.x = new_x
            self.dragging_metric_node.y = new_y
            if self.metric_ruler and self.dragging_metric_node in self.metric_ruler['nodes']:
                nodes = self.metric_ruler['nodes']
                cx = (nodes[0].x + nodes[1].x) / 2
                cy = (nodes[0].y + nodes[1].y) / 2
                self.ruler_center = (cx, cy)
            self.update_metric_labels()  # <-- это уже есть, теперь update_metric_labels обновит и линейку
            self.redraw()
            return

        if self._pending_port is not None:
            self._pending_port = None
            self._drag_started = True

        if self.clicked_port and self.clicked_port.device.is_node:
            if self.highlighted_port:
                self.highlighted_port = None
            if not self.dragging_device:
                self.dragging_device = self.clicked_port.device
                cx, cy = self.to_canvas(self.clicked_port.device.x, self.clicked_port.device.y)
                self.drag_offset = (event.x - cx, event.y - cy)
            new_cx = event.x - self.drag_offset[0]
            new_cy = event.y - self.drag_offset[1]
            new_x, new_y = self.to_logic(new_cx, new_cy)
            self.dragging_device.x = new_x
            self.dragging_device.y = new_y
            self.push_undo()
            self.redraw()
            return

        if self.dragging_device:
            new_cx = event.x - self.drag_offset[0]
            new_cy = event.y - self.drag_offset[1]
            new_x, new_y = self.to_logic(new_cx, new_cy)
            self.dragging_device.x = new_x
            self.dragging_device.y = new_y
            self.redraw()
            return

        if self.pan_start:
            dx = event.x - self.pan_start[0]
            dy = event.y - self.pan_start[1]
            self.offset_x += dx
            self.offset_y += dy
            self.pan_start = (event.x, event.y)
            self.redraw()

    def on_left_release(self, event):
        if self.tool_mode == 'delete_area' and self.area_start:
            x0, y0 = self.area_start
            x1, y1 = event.x, event.y
            # Приводим координаты к нормализованному прямоугольнику
            left = min(x0, x1)
            right = max(x0, x1)
            top = min(y0, y1)
            bottom = max(y0, y1)

            # Удаляем устройства, полностью лежащие внутри области
            devices_to_remove = []
            for dev in self.devices:
                if dev.is_node:
                    # Для узла проверяем, попадает ли его центр внутрь
                    cx, cy = self.to_canvas(dev.x, dev.y)
                    if left <= cx <= right and top <= cy <= bottom:
                        devices_to_remove.append(dev)
                else:
                    # Проверяем все четыре угла устройства
                    x1_dev = dev.x * self.scale + self.offset_x - dev.width / 2 * self.scale
                    y1_dev = dev.y * self.scale + self.offset_y - dev.height / 2 * self.scale
                    x2_dev = dev.x * self.scale + self.offset_x + dev.width / 2 * self.scale
                    y2_dev = dev.y * self.scale + self.offset_y + dev.height / 2 * self.scale
                    # Проверяем, что все углы внутри области
                    if (left <= x1_dev and right >= x2_dev and top <= y1_dev and bottom >= y2_dev):
                        devices_to_remove.append(dev)

            # Удаляем найденные устройства (и их линии)
            for dev in devices_to_remove:
                self.delete_device(dev)

            # Удаляем линии, оба порта которых внутри области
            lines_to_remove = []
            for idx, line in enumerate(self.lines):
                p1 = line['port1']
                p2 = line['port2']
                x1p, y1p = self.to_canvas(*p1.get_abs_pos())
                x2p, y2p = self.to_canvas(*p2.get_abs_pos())
                if (left <= x1p <= right and top <= y1p <= bottom and
                        left <= x2p <= right and top <= y2p <= bottom):
                    lines_to_remove.append(idx)

            # Удаляем линии (в обратном порядке, чтобы индексы не сбивались)
            for idx in reversed(lines_to_remove):
                del self.lines[idx]

            # Очищаем выделение
            if self.area_rect:
                self.canvas.delete(self.area_rect)
                self.area_rect = None
            self.area_start = None
            self.redraw()
            return

        # Остальная часть метода on_left_release (без изменений)
        if self.tool_mode == 'select':
            if self.grid_enabled and self.dragging_device:
                dev = self.dragging_device
                step = self.grid_size
                if dev.is_node:
                    new_x = round(dev.x / step) * step
                    new_y = round(dev.y / step) * step
                else:
                    left_old = round((dev.x - dev.width / 2) / step) * step
                    top_old = round((dev.y - dev.height / 2) / step) * step
                    new_x = left_old + dev.width / 2
                    new_y = top_old + dev.height / 2
                dev.x = new_x
                dev.y = new_y
                self.redraw()

            if self.grid_enabled and self.dragging_device:
                dev = self.dragging_device
                step = self.grid_size
                if dev.is_node:
                    new_x = round(dev.x / step) * step
                    new_y = round(dev.y / step) * step
                else:
                    left_old = round((dev.x - dev.width / 2) / step) * step
                    top_old = round((dev.y - dev.height / 2) / step) * step
                    new_x = left_old + dev.width / 2
                    new_y = top_old + dev.height / 2
                dev.x = new_x
                dev.y = new_y
                self.push_undo()  # <-- сохраняем состояние
                self.redraw()

            if self._pending_port is not None and not self._drag_started:
                self.highlighted_port = self._pending_port
                self.redraw()
            elif self._drag_started:
                self.highlighted_port = None

            self.dragging_device = None
            self.clicked_port = None
            self.pan_start = None
            self._pending_port = None
            self._drag_started = False
            self.dragging_metric_node = None

            if hasattr(self, 'dragging_metric_node') and self.dragging_metric_node and self.grid_enabled:
                step = self.grid_size
                node = self.dragging_metric_node
                node.x = round(node.x / step) * step
                node.y = round(node.y / step) * step
                self.update_metric_labels()
                self.redraw()
                self.dragging_metric_node = None

    def activate_ruler(self):
        """Активировать режим линейки"""
        if self.metric_mode == 'ruler' and self.metric_tool_active:
            self.metric_mode = None
            self.metric_tool_active = False
            self.ruler_center = None
            self.root.title("Сетевой редактор")
            return
        self.metric_mode = 'ruler'
        self.metric_tool_active = True
        self.metric_groups['ruler']['devices'] = []
        self.metric_groups['ruler']['lines'] = []
        self.metric_ruler = None
        self.ruler_center = None
        # Берём длину из настроек
        ruler_px = app_settings.settings.get("ruler_pixels", 200)
        self.ruler_data = (ruler_px, 100)  # (пиксели, сантиметры) – сантиметры всегда 100
        self.ruler_px_per_meter = ruler_px
        self.root.title("Сетевой редактор — Линейка (кликните на холсте)")

    def activate_angle(self):
        """Активировать/деактивировать режим угла"""
        if self.metric_mode == 'angle' and self.metric_tool_active:
            self.metric_mode = None
            self.metric_tool_active = False
            self.root.title("Сетевой редактор")
            return
        self.metric_mode = 'angle'
        self.metric_tool_active = True
        self.angle_nodes = []
        self.metric_groups['angle']['devices'] = []
        self.metric_groups['angle']['lines'] = []
        self.root.title("Сетевой редактор — Угол (кликните 3 точки)")

    def activate_tape(self):
        """Активировать/деактивировать режим рулетки"""
        if self.metric_mode == 'tape' and self.metric_tool_active:
            self.metric_mode = None
            self.metric_tool_active = False
            self.root.title("Сетевой редактор")
            return
        self.metric_mode = 'tape'
        self.metric_tool_active = True
        self.tape_nodes = []
        self.metric_groups['tape']['devices'] = []
        self.metric_groups['tape']['lines'] = []
        self.ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200)
        self.root.title("Сетевой редактор — Рулетка (кликайте для добавления точек)")

    def clear_metric_tool(self, tool_name):
        """Очистить метрики указанного инструмента"""
        if tool_name == 'ruler':
            self.metric_groups['ruler']['devices'] = []
            self.metric_groups['ruler']['lines'] = []
            self.metric_ruler = None
        elif tool_name == 'angle':
            self.metric_groups['angle']['devices'] = []
            self.metric_groups['angle']['lines'] = []
            self.angle_nodes = []
        elif tool_name == 'tape':
            self.metric_groups['tape']['devices'] = []
            self.metric_groups['tape']['lines'] = []
            self.tape_nodes = []
        else:
            for key in self.metric_groups:
                self.metric_groups[key]['devices'] = []
                self.metric_groups[key]['lines'] = []
            self.metric_ruler = None
            self.angle_nodes = []
            self.tape_nodes = []
        self.redraw()

    def show_ruler_menu(self, event):
        if not self.metric_ruler:
            return
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Изменить длину (пиксели)", command=self.edit_ruler_size)
        menu.add_command(label="Удалить линейку", command=lambda: self.clear_metric_tool('ruler'))
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(event.x_root, event.y_root)

    def paste_line_color(self, lidx):
        """Применить скопированный цвет к выбранной линии"""
        if self.copied_line_color is None:
            messagebox.showinfo("Инфо", "Сначала скопируйте цвет с другой линии")
            return
        self.lines[lidx]['color'] = self.copied_line_color
        self.push_undo()
        self.redraw()

    def edit_ruler_size(self):
        from tkinter import simpledialog
        new_px = simpledialog.askstring("Линейка", "Новая длина в пикселях (1 м = 100 см):", parent=self.root)
        if new_px:
            try:
                px = float(new_px)
                if px <= 0:
                    return
                app_settings.settings["ruler_pixels"] = px
                app_settings.save_settings(app_settings.settings)
                self.ruler_data = (px, 100)
                self.ruler_px_per_meter = px
                if self.metric_ruler and self.ruler_center:
                    cx, cy = self.ruler_center
                    length_logic = px / self.scale
                    node1 = Device(cx - length_logic / 2, cy, "узел", 0)
                    node2 = Device(cx + length_logic / 2, cy, "узел", 0)
                    self.metric_groups['ruler']['devices'] = [node1, node2]
                    label = f"{int(px)} px / 100 см"
                    self.metric_groups['ruler']['lines'] = [
                        {'port1': node1.ports[0], 'port2': node2.ports[0], 'label': label}]
                    self.metric_ruler = {'nodes': [node1, node2], 'line': self.metric_groups['ruler']['lines'][0]}
                    self.redraw()
            except:
                pass

    def toggle_metrics_visibility(self):
        self.show_metrics = not self.show_metrics
        self.redraw()

    def on_right_click(self, event):
        # Проверяем клик по линейке
        if self.metric_ruler:
            for node in self.metric_ruler['nodes']:
                px, py = node.ports[0].get_abs_pos()
                px = px * self.scale + self.offset_x
                py = py * self.scale + self.offset_y
                if (event.x - px) ** 2 + (event.y - py) ** 2 <= (20 * self.scale) ** 2:
                    self.show_ruler_menu(event)
                    return
            line = self.metric_ruler['line']
            p1 = line['port1']
            p2 = line['port2']
            x1, y1 = p1.get_abs_pos()
            x2, y2 = p2.get_abs_pos()
            x1 = x1 * self.scale + self.offset_x
            y1 = y1 * self.scale + self.offset_y
            x2 = x2 * self.scale + self.offset_x
            y2 = y2 * self.scale + self.offset_y
            dx = x2 - x1
            dy = y2 - y1
            length = math.hypot(dx, dy)
            if length > 0:
                t = ((event.x - x1) * dx + (event.y - y1) * dy) / (dx * dx + dy * dy)
                t = max(0, min(1, t))
                proj_x = x1 + t * dx
                proj_y = y1 + t * dy
                if math.hypot(event.x - proj_x, event.y - proj_y) <= 15:
                    self.show_ruler_menu(event)
                    return

        # Остальной код (поиск обычных линий, портов, устройств)...
        lidx_line = self.find_line_at(event.x, event.y)
        if lidx_line is not None:
            self.show_line_menu(event.x_root, event.y_root, lidx_line)
            return
        lidx = self.find_label_at(event.x, event.y)
        if lidx is not None:
            self.show_label_menu(event.x_root, event.y_root, lidx)
            return
        port = self.find_port_at(event.x, event.y)
        if port:
            if port.device.is_node:
                self.show_device_menu(event.x_root, event.y_root, port.device)
            else:
                self.show_port_menu(event.x_root, event.y_root, port)
            return
        dev = self.find_device_at(event.x, event.y)
        if dev:
            self.show_device_menu(event.x_root, event.y_root, dev)
            return

    def on_right_drag(self, event):
        pass

    def on_mousewheel(self, event):
        if event.num == 5 or (hasattr(event, 'delta') and event.delta < 0):
            factor = 0.9
        elif event.num == 4 or (hasattr(event, 'delta') and event.delta > 0):
            factor = 1.1
        else:
            return
        cx, cy = event.x, event.y
        logic_x, logic_y = self.to_logic(cx, cy)
        new_scale = self.scale * factor
        if new_scale > 5.0:
            new_scale = 5.0
        elif new_scale < 0.1:
            new_scale = 0.1
        self.scale = new_scale
        new_cx, new_cy = self.to_canvas(logic_x, logic_y)
        self.offset_x += cx - new_cx
        self.offset_y += cy - new_cy
        percent = int(self.scale * 100)
        self.zoom_scale.set(percent)
        self.zoom_entry.delete(0, tk.END)
        self.zoom_entry.insert(0, str(percent))
        self.zoom_label.config(text=f"{percent}%")
        self.bg_tile_cache.clear()
        self.redraw()
        if event.num == 5 or (hasattr(event, 'delta') and event.delta < 0):
            factor = 0.9
        elif event.num == 4 or (hasattr(event, 'delta') and event.delta > 0):
            factor = 1.1
        else:
            return
        cx, cy = event.x, event.y
        logic_x, logic_y = self.to_logic(cx, cy)
        new_scale = self.scale * factor
        if new_scale > 5.0:
            new_scale = 5.0
        elif new_scale < 0.1:
            new_scale = 0.1
        self.scale = new_scale
        new_cx, new_cy = self.to_canvas(logic_x, logic_y)
        self.offset_x += cx - new_cx
        self.offset_y += cy - new_cy
        percent = int(self.scale * 100)
        self.zoom_scale.set(percent)
        self.zoom_entry.delete(0, tk.END)
        self.zoom_entry.insert(0, str(percent))
        self.zoom_label.config(text=f"{percent}%")
        self.redraw()

    def find_metric_node_at(self, cx, cy, threshold=None):
        node_radius = app_settings.settings.get("metric_node_radius", 4)
        if threshold is None:
            threshold = node_radius * self.scale + 3
        for group in self.metric_groups.values():
            for dev in group['devices']:
                if not dev.ports:
                    continue
                p = dev.ports[0]
                px, py = p.get_abs_pos()
                px = px * self.scale + self.offset_x
                py = py * self.scale + self.offset_y
                if (cx - px) ** 2 + (cy - py) ** 2 <= threshold ** 2:
                    return dev
        return None

    # ---------- Контекстные меню ----------
    def toggle_metrics_panel(self):
        if self.metrics_panel.winfo_ismapped():
            self.metrics_panel.pack_forget()
            self.exit_btn.pack_forget()
            self.metric_mode = None
            self.metric_tool_active = False
            self.root.title("Сетевой редактор")
        else:
            if self.devices_panel.winfo_ismapped():
                self.devices_panel.pack_forget()
            if self.delete_panel.winfo_ismapped():
                self.delete_panel.pack_forget()
            self.metrics_panel.pack(fill=tk.X, padx=5, pady=5)
            self.exit_btn.pack(fill=tk.X, padx=5, pady=2)
            self.root.title("Сетевой редактор — режим: метрики")
            self.tool_mode = 'select'

    def show_port_menu(self, x, y, port):
        menu = tk.Menu(self.root, tearoff=0)
        lines = [line for line in self.lines if line['port1'] == port or line['port2'] == port]
        if lines:
            menu.add_command(label="Удалить все линии на порту", command=lambda: self.delete_lines_for_port(port))
        else:
            menu.add_command(label="Нет линий", state=tk.DISABLED)
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(x, y)

    def show_device_menu(self, x, y, dev):
        menu = tk.Menu(self.root, tearoff=0)
        display_name = dev.get_display_name()
        menu.add_command(label=f"Удалить {display_name}", command=lambda: self.delete_device(dev))
        menu.add_command(label="Изменить название", command=lambda: self.change_device_name(dev))
        menu.add_command(label="Повернуть на 90°", command=lambda: self.rotate_device(dev))
        if not dev.is_node:
            menu.add_command(label="Изменить размер", command=lambda: self.resize_device(dev))
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(x, y)

    def show_line_menu(self, x, y, lidx):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Изменить цвет", command=lambda: self.change_line_color(lidx))
        menu.add_separator()
        menu.add_command(label="Копировать цвет", command=lambda: self.copy_line_color(lidx))
        menu.add_command(label="Вставить цвет", command=lambda: self.paste_line_color(lidx))
        menu.add_separator()
        menu.add_command(label="Тип линии", command=lambda: self.change_line_dash(lidx))
        menu.add_command(label="Задать название", command=lambda: self.set_line_label(lidx))
        menu.add_command(label="Удалить название", command=lambda: self.clear_line_label(lidx))
        menu.add_separator()
        menu.add_command(label="Удалить линию", command=lambda: self.delete_line(lidx))
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(x, y)

    def show_label_menu(self, x, y, lidx):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Изменить название", command=lambda: self.set_line_label(lidx))
        menu.add_command(label="Удалить название", command=lambda: self.clear_line_label(lidx))
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(x, y)

    # ---------- Действия ----------
    def delete_lines_for_port(self, port):
        self.lines = [line for line in self.lines if line['port1'] != port and line['port2'] != port]
        self.push_undo()  # <-- сохраняем состояние
        self.redraw()

    def delete_device(self, dev):
        port_ids = [p for p in dev.ports]
        self.lines = [line for line in self.lines if line['port1'] not in port_ids and line['port2'] not in port_ids]
        self.devices.remove(dev)
        if self.highlighted_port and self.highlighted_port.device == dev:
            self.highlighted_port = None
        self.push_undo()  # <-- сохраняем состояние
        self.redraw()

    def change_device_name(self, dev):
        if dev.type in ["транзит", "переход_вверх", "переход_вниз"]:
            messagebox.showinfo("Инфо", "Название этого устройства нельзя изменить")
            return
        new_name = simpledialog.askstring("Изменить название", "Введите дополнительное название (или оставьте пустым):",
                                          parent=self.root)
        if new_name is not None:
            dev.custom_name = new_name.strip()
            self.push_undo()  # <-- сохраняем состояние
            self.redraw()

    def rotate_device(self, dev):
        dev.rotate()
        self.push_undo()  # <-- сохраняем состояние
        self.redraw()

    def resize_device(self, dev):
        if dev.is_node:
            messagebox.showinfo("Инфо", "Узел нельзя изменить")
            return

        units = app_settings.settings.get("units", "px")
        ruler_px = app_settings.settings.get("ruler_pixels", 200)
        if ruler_px <= 0:
            ruler_px = 200
        cm_to_px = ruler_px / 100.0

        dialog = tk.Toplevel(self.root)
        dialog.title("Изменение размера устройства")
        dialog.geometry("320x300")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.focus_force()

        def px_to_unit(px):
            if px is None:
                return 0
            if units == "cm":
                return px / cm_to_px
            return px

        current_w = dev.width if dev.width is not None else 80
        current_h = dev.height if dev.height is not None else 40
        display_w = px_to_unit(current_w)
        display_h = px_to_unit(current_h)

        row = 0
        tk.Label(dialog, text=f"Ширина ({units}):").grid(row=row, column=0, padx=5, pady=5, sticky='e')
        entry_w = tk.Entry(dialog, width=10)
        entry_w.insert(0, f"{display_w:.2f}" if units == "cm" else str(int(display_w)))
        entry_w.grid(row=row, column=1, padx=5, pady=5)
        row += 1

        tk.Label(dialog, text=f"Высота ({units}):").grid(row=row, column=0, padx=5, pady=5, sticky='e')
        entry_h = tk.Entry(dialog, width=10)
        entry_h.insert(0, f"{display_h:.2f}" if units == "cm" else str(int(display_h)))
        entry_h.grid(row=row, column=1, padx=5, pady=5)
        row += 1

        tk.Label(dialog, text="Радиус портов:").grid(row=row, column=0, padx=5, pady=5, sticky='e')
        entry_radius = tk.Entry(dialog, width=10)
        current_radius = dev.user_port_radius if dev.user_port_radius is not None else app_settings.settings.get(
            "port_radius", 5)
        entry_radius.insert(0, str(float(current_radius)))
        entry_radius.grid(row=row, column=1, padx=5, pady=5)
        row += 1

        if dev.type in ["коммутатор", "кросс"]:
            tk.Label(dialog, text="Расст. между портами:").grid(row=row, column=0, padx=5, pady=5, sticky='e')
            entry_gap = tk.Entry(dialog, width=10)
            current_gap = dev.user_gap if dev.user_gap is not None else app_settings.settings.get("port_gap", 6)
            entry_gap.insert(0, str(float(current_gap)))
            entry_gap.grid(row=row, column=1, padx=5, pady=5)
            row += 1
        else:
            entry_gap = None

        def apply():
            try:
                w_str = entry_w.get().strip().replace(',', '.')
                h_str = entry_h.get().strip().replace(',', '.')
                if not w_str or not h_str:
                    messagebox.showerror("Ошибка", "Введите числа")
                    return
                w = float(w_str)
                h = float(h_str)

                if units == "cm":
                    w_px = int(round(w * cm_to_px))
                    h_px = int(round(h * cm_to_px))
                else:
                    w_px = int(round(w))
                    h_px = int(round(h))

                if w_px < 5 or h_px < 5 or w_px > 50000 or h_px > 50000:
                    messagebox.showerror("Ошибка",
                                         f"Размеры должны быть от 5 до 50000 {'пикселей' if units == 'px' else 'см'}")
                    return

                dev.set_size(w_px, h_px)

                # Радиус портов – может быть float
                radius_str = entry_radius.get().strip().replace(',', '.')
                if radius_str:
                    radius_val = float(radius_str)
                    if radius_val < 0:
                        messagebox.showerror("Ошибка", "Радиус портов должен быть >= 0")
                        return
                    dev.user_port_radius = radius_val

                if entry_gap is not None:
                    gap_str = entry_gap.get().strip().replace(',', '.')
                    if gap_str:
                        gap_val = float(gap_str)
                        if gap_val < 0:
                            messagebox.showerror("Ошибка", "Расстояние между портами должно быть >= 0")
                            return
                        dev.user_gap = gap_val

                self.redraw()
                dialog.destroy()
            except ValueError as e:
                messagebox.showerror("Ошибка", f"Введите корректные числа: {e}")

        tk.Button(dialog, text="Применить", command=apply).grid(row=row, column=0, columnspan=2, pady=10)
        dialog.wait_window()

    def update_ruler_scale(self):
        """Пересчитать линейку при изменении масштаба (сохраняя длину в пикселях и центр)"""
        if not self.metric_ruler or self.ruler_center is None:
            return
        cx, cy = self.ruler_center
        length_px, _ = self.ruler_data
        length_logic = length_px / self.scale
        node1 = Device(cx - length_logic / 2, cy, "узел", 0)
        node2 = Device(cx + length_logic / 2, cy, "узел", 0)
        self.metric_groups['ruler']['devices'] = [node1, node2]
        label = "100 см / 1 м"
        self.metric_groups['ruler']['lines'] = [{'port1': node1.ports[0], 'port2': node2.ports[0], 'label': label}]
        self.metric_ruler = {'nodes': [node1, node2], 'line': self.metric_groups['ruler']['lines'][0]}
        # Не вызываем redraw, чтобы избежать циклов – redraw вызывается снаружи

    def delete_line(self, lidx):
        del self.lines[lidx]
        self.push_undo()  # <-- сохраняем состояние
        self.redraw()

    def change_line_color(self, lidx):
        color = colorchooser.askcolor(title="Выберите цвет линии", parent=self.root)
        if color and color[1]:
            self.lines[lidx]['color'] = color[1]
            self.push_undo()  # <-- сохраняем состояние
            self.redraw()

    def change_line_dash(self, lidx):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Сплошная", command=lambda: self.set_dash(lidx, None))
        menu.add_command(label="Пунктир (короткий)", command=lambda: self.set_dash(lidx, (4, 4)))
        menu.add_command(label="Пунктир (длинный)", command=lambda: self.set_dash(lidx, (8, 4)))
        menu.add_command(label="Точка-тире", command=lambda: self.set_dash(lidx, (2, 4, 8, 4)))
        menu.add_command(label="Точки", command=lambda: self.set_dash(lidx, (2, 4)))
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def set_dash(self, lidx, dash):
        self.lines[lidx]['dash'] = dash
        self.push_undo()  # <-- сохраняем состояние
        self.redraw()

    def set_line_label(self, lidx):
        text = simpledialog.askstring("Название линии", "Введите текст метки:", parent=self.root)
        if text is not None:
            self.lines[lidx]['label'] = text.strip()
            self.push_undo()  # <-- сохраняем состояние
            self.redraw()

    def clear_line_label(self, lidx):
        self.lines[lidx]['label'] = ''
        self.push_undo()  # <-- сохраняем состояние
        self.redraw()

    def update_total_tape_length(self):
        """Обновить общую длину рулетки"""
        devices = self.metric_groups['tape']['devices']
        if len(devices) < 2:
            self.tape_total_length = 0
            return
        ruler_px = app_settings.settings.get("ruler_pixels", 200)
        total_px = 0
        for i in range(len(devices) - 1):
            p1 = devices[i].ports[0]
            p2 = devices[i + 1].ports[0]
            x1, y1 = p1.get_abs_pos()
            x2, y2 = p2.get_abs_pos()
            length_logic = math.hypot(x2 - x1, y2 - y1)
            length_px = length_logic * self.scale
            total_px += length_px
        self.tape_total_length = total_px / ruler_px

    # ---------- Окно настроек ----------
    def open_settings_window(self):
        win = tk.Toplevel(self.root)
        win.title("Настройки")
        win.geometry("500x600")
        win.transient(self.root)
        win.grab_set()
        win.focus_force()

        # Верхняя панель с вкладками
        tab_frame = tk.Frame(win)
        tab_frame.pack(fill=tk.X, padx=5, pady=5)

        btn_general = tk.Button(tab_frame, text="Общие настройки", width=20)
        btn_general.pack(side=tk.LEFT, padx=2)

        btn_devices = tk.Button(tab_frame, text="Настройки устройств", width=20)
        btn_devices.pack(side=tk.LEFT, padx=2)

        btn_metrics = tk.Button(tab_frame, text="Настройки метрик", width=20)
        btn_metrics.pack(side=tk.LEFT, padx=2)

        content_frame = tk.Frame(win)
        content_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # ---------- Вкладка "Общие настройки" ----------
        general_frame = tk.Frame(content_frame)
        general_canvas = tk.Canvas(general_frame, highlightthickness=0)
        general_scrollbar = tk.Scrollbar(general_frame, orient=tk.VERTICAL, command=general_canvas.yview)
        general_canvas.configure(yscrollcommand=general_scrollbar.set)
        general_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        general_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        general_inner = tk.Frame(general_canvas)
        general_canvas.create_window((0, 0), window=general_inner, anchor="nw")

        def configure_general(event):
            general_canvas.configure(scrollregion=general_canvas.bbox("all"))

        general_inner.bind("<Configure>", configure_general)

        # ---------- Вкладка "Настройки устройств" ----------
        devices_frame = tk.Frame(content_frame)
        devices_canvas = tk.Canvas(devices_frame, highlightthickness=0)
        devices_scrollbar = tk.Scrollbar(devices_frame, orient=tk.VERTICAL, command=devices_canvas.yview)
        devices_canvas.configure(yscrollcommand=devices_scrollbar.set)
        devices_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        devices_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        devices_inner = tk.Frame(devices_canvas)
        devices_canvas.create_window((0, 0), window=devices_inner, anchor="nw")

        def configure_devices(event):
            devices_canvas.configure(scrollregion=devices_canvas.bbox("all"))

        devices_inner.bind("<Configure>", configure_devices)

        # ---------- Вкладка "Настройки метрик" ----------
        metrics_frame = tk.Frame(content_frame)
        metrics_canvas = tk.Canvas(metrics_frame, highlightthickness=0)
        metrics_scrollbar = tk.Scrollbar(metrics_frame, orient=tk.VERTICAL, command=metrics_canvas.yview)
        metrics_canvas.configure(yscrollcommand=metrics_scrollbar.set)
        metrics_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        metrics_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        metrics_inner = tk.Frame(metrics_canvas)
        metrics_canvas.create_window((0, 0), window=metrics_inner, anchor="nw")

        def configure_metrics(event):
            metrics_canvas.configure(scrollregion=metrics_canvas.bbox("all"))

        metrics_inner.bind("<Configure>", configure_metrics)

        # По умолчанию показываем "Общие настройки"
        general_frame.pack(fill=tk.BOTH, expand=True)
        devices_frame.pack_forget()
        metrics_frame.pack_forget()

        def show_general():
            general_frame.pack(fill=tk.BOTH, expand=True)
            devices_frame.pack_forget()
            metrics_frame.pack_forget()
            btn_general.config(relief=tk.SUNKEN)
            btn_devices.config(relief=tk.RAISED)
            btn_metrics.config(relief=tk.RAISED)

        def show_devices():
            devices_frame.pack(fill=tk.BOTH, expand=True)
            general_frame.pack_forget()
            metrics_frame.pack_forget()
            btn_devices.config(relief=tk.SUNKEN)
            btn_general.config(relief=tk.RAISED)
            btn_metrics.config(relief=tk.RAISED)

        def show_metrics():
            metrics_frame.pack(fill=tk.BOTH, expand=True)
            general_frame.pack_forget()
            devices_frame.pack_forget()
            btn_metrics.config(relief=tk.SUNKEN)
            btn_general.config(relief=tk.RAISED)
            btn_devices.config(relief=tk.RAISED)

        btn_general.config(command=show_general, relief=tk.SUNKEN)
        btn_devices.config(command=show_devices, relief=tk.RAISED)
        btn_metrics.config(command=show_metrics, relief=tk.RAISED)

        # ---------- Заполнение "Общие настройки" ----------
        current = app_settings.settings.copy()

        # Радиус портов
        f1 = tk.Frame(general_inner)
        f1.pack(fill=tk.X, pady=2)
        tk.Label(f1, text="Радиус портов:").pack(side=tk.LEFT)
        port_radius_var = tk.StringVar(value=str(current.get("port_radius", 5)))
        tk.Entry(f1, textvariable=port_radius_var, width=8).pack(side=tk.RIGHT)

        # Радиус узлов
        f2 = tk.Frame(general_inner)
        f2.pack(fill=tk.X, pady=2)
        tk.Label(f2, text="Радиус узлов:").pack(side=tk.LEFT)
        node_radius_var = tk.StringVar(value=str(current.get("node_radius", 4)))
        tk.Entry(f2, textvariable=node_radius_var, width=8).pack(side=tk.RIGHT)

        # Размер меток линий
        f3 = tk.Frame(general_inner)
        f3.pack(fill=tk.X, pady=2)
        tk.Label(f3, text="Размер меток линий:").pack(side=tk.LEFT)
        line_label_var = tk.StringVar(value=str(current.get("line_label_size", 8)))
        tk.Entry(f3, textvariable=line_label_var, width=8).pack(side=tk.RIGHT)

        # Порог трубы
        f4 = tk.Frame(general_inner)
        f4.pack(fill=tk.X, pady=2)
        tk.Label(f4, text="Порог трубы (масштаб):").pack(side=tk.LEFT)
        tube_var = tk.StringVar(value=str(current.get("tube_threshold", 3.0)))
        tk.Entry(f4, textvariable=tube_var, width=8).pack(side=tk.RIGHT)

        # Ширина линий
        f5 = tk.Frame(general_inner)
        f5.pack(fill=tk.X, pady=2)
        tk.Label(f5, text="Ширина линий:").pack(side=tk.LEFT)
        line_width_var = tk.StringVar(value=str(current.get("line_width", 2)))
        tk.Entry(f5, textvariable=line_width_var, width=8).pack(side=tk.RIGHT)

        # Толщина труб
        f_tube_width = tk.Frame(general_inner)
        f_tube_width.pack(fill=tk.X, pady=2)
        tk.Label(f_tube_width, text="Толщина труб:").pack(side=tk.LEFT)
        tube_width_var = tk.StringVar(value=str(current.get("tube_line_width", 1)))
        tk.Entry(f_tube_width, textvariable=tube_width_var, width=8).pack(side=tk.RIGHT)

        # Сетка
        grid_enabled_var = tk.BooleanVar(value=current.get("grid_enabled", True))
        cb = tk.Checkbutton(general_inner, text="Включить сетку", variable=grid_enabled_var)
        cb.pack(anchor=tk.W, pady=2)

        f_grid = tk.Frame(general_inner)
        f_grid.pack(fill=tk.X, pady=2)
        tk.Label(f_grid, text="Размер ячейки (логические единицы):").pack(side=tk.LEFT)
        grid_size_var = tk.StringVar(value=str(current.get("grid_size", 20)))
        tk.Entry(f_grid, textvariable=grid_size_var, width=8).pack(side=tk.RIGHT)

        # Единицы измерения
        units_frame = tk.Frame(general_inner)
        units_frame.pack(fill=tk.X, pady=5)
        tk.Label(units_frame, text="Единицы измерения для размеров устройств:").pack(anchor=tk.W)
        units_var = tk.StringVar(value=current.get("units", "px"))
        tk.Radiobutton(units_frame, text="Пиксели", variable=units_var, value="px").pack(anchor=tk.W)
        tk.Radiobutton(units_frame, text="Сантиметры", variable=units_var, value="cm").pack(anchor=tk.W)

        # Длина линейки в пикселях (1 метр)
        f_ruler = tk.Frame(general_inner)
        f_ruler.pack(fill=tk.X, pady=2)
        tk.Label(f_ruler, text="Длина линейки (пиксели) = 1 м:").pack(side=tk.LEFT)
        ruler_px_var = tk.StringVar(value=str(current.get("ruler_pixels", 200)))
        tk.Entry(f_ruler, textvariable=ruler_px_var, width=8).pack(side=tk.RIGHT)

        # ---------- Заполнение "Настройки устройств" ----------
        device_types = ['коммутатор', 'кросс', 'роутер', 'сервер', 'камера', 'компьютер', 'муфта', 'принтер',
                        'переход_вверх', 'переход_вниз', 'транзит']
        device_frames = {}

        for dtype in device_types:
            df = tk.Frame(devices_inner, relief=tk.GROOVE, bd=2)
            df.pack(fill=tk.X, pady=3)
            tk.Label(df, text=dtype, font=("Arial", 10, "bold")).pack(anchor=tk.W)

            defaults = current.get("device_defaults", {}).get(dtype, {})
            fw = tk.Frame(df)
            fw.pack(fill=tk.X)
            tk.Label(fw, text="Ширина:").pack(side=tk.LEFT)
            w_var = tk.StringVar(value=str(defaults.get("width", 80)))
            tk.Entry(fw, textvariable=w_var, width=8).pack(side=tk.LEFT, padx=5)
            df.width_var = w_var

            fh = tk.Frame(df)
            fh.pack(fill=tk.X)
            tk.Label(fh, text="Высота:").pack(side=tk.LEFT)
            h_var = tk.StringVar(value=str(defaults.get("height", 40)))
            tk.Entry(fh, textvariable=h_var, width=8).pack(side=tk.LEFT, padx=5)
            df.height_var = h_var

            fc = tk.Frame(df)
            fc.pack(fill=tk.X)
            tk.Label(fc, text="Цвет заливки:").pack(side=tk.LEFT)
            fill_var = tk.StringVar(value=defaults.get("fill", "lightgray"))
            tk.Entry(fc, textvariable=fill_var, width=12).pack(side=tk.LEFT, padx=5)
            df.fill_var = fill_var

            fo = tk.Frame(df)
            fo.pack(fill=tk.X)
            tk.Label(fo, text="Цвет контура:").pack(side=tk.LEFT)
            outline_var = tk.StringVar(value=defaults.get("outline", "black"))
            tk.Entry(fo, textvariable=outline_var, width=12).pack(side=tk.LEFT, padx=5)
            df.outline_var = outline_var

            device_frames[dtype] = df

        # Для узла – только цвета
        uf = tk.Frame(devices_inner, relief=tk.GROOVE, bd=2)
        uf.pack(fill=tk.X, pady=3)
        tk.Label(uf, text="узел (цвета)", font=("Arial", 10, "bold")).pack(anchor=tk.W)
        defaults = current.get("device_defaults", {}).get("узел", {})
        fcf = tk.Frame(uf)
        fcf.pack(fill=tk.X)
        tk.Label(fcf, text="Цвет заливки:").pack(side=tk.LEFT)
        u_fill_var = tk.StringVar(value=defaults.get("fill", "white"))
        tk.Entry(fcf, textvariable=u_fill_var, width=12).pack(side=tk.LEFT, padx=5)
        uf.fill_var = u_fill_var

        fco = tk.Frame(uf)
        fco.pack(fill=tk.X)
        tk.Label(fco, text="Цвет контура:").pack(side=tk.LEFT)
        u_outline_var = tk.StringVar(value=defaults.get("outline", "black"))
        tk.Entry(fco, textvariable=u_outline_var, width=12).pack(side=tk.LEFT, padx=5)
        uf.outline_var = u_outline_var
        device_frames["узел"] = uf

        # ---------- Заполнение "Настройки метрик" ----------
        f_m1 = tk.Frame(metrics_inner)
        f_m1.pack(fill=tk.X, pady=2)
        tk.Label(f_m1, text="Радиус узлов метрик:").pack(side=tk.LEFT)
        metric_node_radius_var = tk.StringVar(value=str(current.get("metric_node_radius", 4)))
        tk.Entry(f_m1, textvariable=metric_node_radius_var, width=8).pack(side=tk.RIGHT)

        f_m2 = tk.Frame(metrics_inner)
        f_m2.pack(fill=tk.X, pady=2)
        tk.Label(f_m2, text="Цвет заливки узлов:").pack(side=tk.LEFT)
        metric_node_fill_var = tk.StringVar(value=current.get("metric_node_fill", "lightgray"))
        tk.Entry(f_m2, textvariable=metric_node_fill_var, width=12).pack(side=tk.RIGHT)

        f_m3 = tk.Frame(metrics_inner)
        f_m3.pack(fill=tk.X, pady=2)
        tk.Label(f_m3, text="Цвет контура узлов:").pack(side=tk.LEFT)
        metric_node_outline_var = tk.StringVar(value=current.get("metric_node_outline", "gray"))
        tk.Entry(f_m3, textvariable=metric_node_outline_var, width=12).pack(side=tk.RIGHT)

        f_m4 = tk.Frame(metrics_inner)
        f_m4.pack(fill=tk.X, pady=2)
        tk.Label(f_m4, text="Толщина линии метрик:").pack(side=tk.LEFT)
        metric_line_width_var = tk.StringVar(value=str(current.get("metric_line_width", 2)))
        tk.Entry(f_m4, textvariable=metric_line_width_var, width=8).pack(side=tk.RIGHT)

        f_m5 = tk.Frame(metrics_inner)
        f_m5.pack(fill=tk.X, pady=2)
        tk.Label(f_m5, text="Цвет линии метрик:").pack(side=tk.LEFT)
        metric_line_color_var = tk.StringVar(value=current.get("metric_line_color", "gray70"))
        tk.Entry(f_m5, textvariable=metric_line_color_var, width=12).pack(side=tk.RIGHT)

        # ---------- Кнопки сохранения/отмены ----------
        btn_frame = tk.Frame(win)
        btn_frame.pack(pady=10)

        def save_and_close():
            try:
                current["port_radius"] = int(port_radius_var.get())
                current["node_radius"] = int(node_radius_var.get())
                current["line_label_size"] = int(line_label_var.get())
                current["tube_threshold"] = float(tube_var.get())
                current["line_width"] = int(line_width_var.get())
                current["tube_line_width"] = float(tube_width_var.get()) if tube_width_var.get() else 3.0

                for dtype in device_types:
                    df = device_frames.get(dtype)
                    if not df:
                        continue
                    if dtype == "узел":
                        current["device_defaults"][dtype]["fill"] = df.fill_var.get()
                        current["device_defaults"][dtype]["outline"] = df.outline_var.get()
                    else:
                        current["device_defaults"][dtype]["width"] = int(df.width_var.get())
                        current["device_defaults"][dtype]["height"] = int(df.height_var.get())
                        current["device_defaults"][dtype]["fill"] = df.fill_var.get()
                        current["device_defaults"][dtype]["outline"] = df.outline_var.get()

                current["grid_enabled"] = grid_enabled_var.get()
                current["grid_size"] = int(grid_size_var.get())
                current["units"] = units_var.get()
                current["ruler_pixels"] = float(ruler_px_var.get()) if ruler_px_var.get() else 200

                # Настройки метрик
                current["metric_node_radius"] = int(metric_node_radius_var.get())
                current["metric_node_fill"] = metric_node_fill_var.get()
                current["metric_node_outline"] = metric_node_outline_var.get()
                current["metric_line_width"] = int(metric_line_width_var.get())
                current["metric_line_color"] = metric_line_color_var.get()

                app_settings.save_settings(current)
                app_settings.settings = current
                self.grid_enabled = current["grid_enabled"]
                self.grid_size = current["grid_size"]
                self.ruler_px_per_meter = current["ruler_pixels"]
                self.ruler_data = (current["ruler_pixels"], 100) if hasattr(self, 'ruler_data') else (200, 100)
                self.redraw()
                win.destroy()
                messagebox.showinfo("Успех", "Настройки сохранены и применены")
            except ValueError as e:
                messagebox.showerror("Ошибка", f"Неверное значение: {e}")

        tk.Button(btn_frame, text="Сохранить", command=save_and_close).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Отмена", command=win.destroy).pack(side=tk.LEFT, padx=5)

    def on_closing(self):
        if self.after_id:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        if self.current_project_path and (self.devices or self.lines):
            if messagebox.askyesno("Сохранить изменения", "Сохранить изменения перед выходом?"):
                self.save_project()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = NetworkEditor(root)
    root.mainloop()