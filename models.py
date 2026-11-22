# -*- coding: utf-8 -*-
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

    def get_canvas_pos(self, scale, offset_x, offset_y):
        x, y = self.get_abs_pos()
        return x * scale + offset_x, y * scale + offset_y


class Device:
    NODE_TYPE = "узел"
    GRID_TYPES = ("коммутатор", "кросс")
    FIXED_NAME_TYPES = ("транзит", "переход_вверх", "переход_вниз")

    SIMPLE_DEFAULTS = {
        "роутер": (80, 40), "сервер": (80, 40), "камера": (60, 60),
        "компьютер": (80, 40), "муфта": (80, 40), "принтер": (80, 40),
        "переход_вверх": (60, 30), "переход_вниз": (60, 30), "транзит": (80, 30),
    }

    def __init__(self, x, y, dev_type, num_ports=0, rows=None):
        self.x = x
        self.y = y
        self.type = dev_type
        self.num_ports = num_ports
        self.ports = []
        self.angle = 0
        self.is_node = (dev_type == self.NODE_TYPE)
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
            self.ports.append(Port(self, 0, 0, ""))
        else:
            defaults = self._defaults()
            self.width = defaults.get("width", 80)
            self.height = defaults.get("height", 40)
            self.update_ports()

    def _defaults(self):
        return app_settings.settings.get("device_defaults", {}).get(self.type, {})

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
        if new_width >= 5 and new_height >= 5:
            self.user_width = new_width
            self.user_height = new_height
            self.width = new_width
            self.height = new_height
            self.update_ports()

    def rotate(self):
        self.angle = (self.angle + 90) % 360
        self.width, self.height = self.height, self.width

    def canvas_bbox(self, scale, offset_x, offset_y, margin=0):
        cx = self.x * scale + offset_x
        cy = self.y * scale + offset_y
        hw = self.width / 2 * scale + margin
        hh = self.height / 2 * scale + margin
        return cx - hw, cy - hh, cx + hw, cy + hh

    def update_ports(self):
        self.ports = []
        if self.is_node:
            self.ports.append(Port(self, 0, 0, ""))
        elif self.type in self.GRID_TYPES:
            self._build_grid_ports()
        else:
            self._build_simple_ports()

    def _grid_metrics(self):
        radius = (self.user_port_radius if self.user_port_radius is not None
                  else app_settings.settings.get("port_radius", 5))
        gap = (self.user_gap if self.user_gap is not None
               else app_settings.settings.get("port_gap", 6))
        n = self.num_ports if self.num_ports > 0 else 4
        rows = self.user_rows if self.user_rows is not None else 1
        if rows < 1 or n % rows != 0:
            rows = 1
        return radius, gap, n, rows

    def _build_grid_ports(self):
        radius, gap, n, rows = self._grid_metrics()
        offset = 12
        ports_per_row = n // rows

        if rows > 1:
            min_width = 2 * offset + 2 * radius + (rows - 1) * (gap + 2 * radius)
        else:
            min_width = 2 * offset + 2 * radius
        min_height = 2 * offset + ports_per_row * (2 * radius + gap) - gap

        w = self.user_width if self.user_width is not None else max(80, min_width)
        h = self.user_height if self.user_height is not None else max(40, min_height)
        w = max(w, min_width)
        h = max(h, min_height)
        self.width, self.height = w, h

        y_centers = self._grid_row_centers(h, offset, ports_per_row)

        if rows == 1:
            for i in range(n):
                y = y_centers[i] if i < len(y_centers) else 0
                self.ports.append(Port(self, w / 2, y, f"P{i + 1}"))
            return

        x_offsets = self._grid_column_offsets(rows)
        for r in range(rows):
            for i in range(ports_per_row):
                index = r * ports_per_row + i
                if index >= n:
                    break
                self.ports.append(Port(self, w / 2 + x_offsets[r], y_centers[i], f"P{index + 1}"))

    @staticmethod
    def _grid_row_centers(h, offset, ports_per_row):
        if ports_per_row == 1:
            return [0]
        usable_h = max(10, h - 2 * offset)
        step = usable_h / (ports_per_row - 1)
        return [offset + i * step - h / 2 for i in range(ports_per_row)]

    @staticmethod
    def _grid_column_offsets(rows, col_offset=16):
        left_rows = rows // 2
        offsets = []
        for r in range(rows):
            if r < left_rows:
                offsets.append(-col_offset * (left_rows - r))
            else:
                offsets.append(col_offset * (r - left_rows + 1))
        return offsets

    def _resolve_simple_size(self):
        def_w, def_h = self.SIMPLE_DEFAULTS.get(self.type, (80, 40))
        defaults = self._defaults()
        w = self.user_width if self.user_width is not None else defaults.get("width", def_w)
        h = self.user_height if self.user_height is not None else defaults.get("height", def_h)
        self.width = max(20, w)
        self.height = max(20, h)
        return self.width, self.height

    def _build_simple_ports(self):
        w, h = self._resolve_simple_size()
        t = self.type
        if t == "роутер":
            self.ports.append(Port(self, -w / 2, 0, "WAN"))
            spacing = h / 5
            for i in range(4):
                self.ports.append(Port(self, w / 2, spacing * (i + 1) - h / 2, f"LAN{i + 1}"))
        elif t == "сервер":
            self.ports.append(Port(self, -w / 2, -h / 3, "Вход"))
            self.ports.append(Port(self, -w / 2, h / 3, "Выход"))
        elif t == "камера":
            self.ports.append(Port(self, -w / 2, 0, "Видео"))
        elif t in ("компьютер", "принтер"):
            self.ports.append(Port(self, -w / 2, 0, "Сеть"))
        elif t == "муфта":
            self.ports.append(Port(self, -w / 2, 0, "Вход"))
            self.ports.append(Port(self, w / 2, 0, "Выход"))
        elif t in ("переход_вверх", "переход_вниз"):
            self.ports.append(Port(self, -w / 2, 0, "Линия"))
        elif t == "транзит":
            pass
        else:
            self.ports.append(Port(self, -w / 2, 0, "Port"))

    def draw(self, canvas, scale, offset_x, offset_y):
        self.canvas_items.clear()
        for p in self.ports:
            p.canvas_items.clear()

        # Получаем пороги LOD из настроек (в процентах масштаба)
        t_full = app_settings.settings.get("lod_full_threshold", 400)
        t_blurry = app_settings.settings.get("lod_blurry_threshold", 150)
        t_medium = app_settings.settings.get("lod_medium_threshold", 50)
        t_low = app_settings.settings.get("lod_low_threshold", 20)

        scale_percent = scale * 100

        # Уровень 5: вообще минимальная — только крупные объекты
        if scale_percent < t_low:
            self._draw_level5_minimal(canvas, scale, offset_x, offset_y)
            return
        # Уровень 4: минимальная — точки
        if scale_percent < t_medium:
            self._draw_level4_low(canvas, scale, offset_x, offset_y)
            return
        # Уровень 3: неполная + мыльная — серые прямоугольники
        if scale_percent < t_blurry:
            self._draw_level3_medium(canvas, scale, offset_x, offset_y)
            return
        # Уровень 2: мыльная — цветные прямоугольники без портов
        if scale_percent < t_full:
            self._draw_level2_blurry(canvas, scale, offset_x, offset_y)
            return
        # Уровень 1: полная прогрузка
        self._draw_level1_full(canvas, scale, offset_x, offset_y)

    def _draw_level1_full(self, canvas, scale, offset_x, offset_y):
        """Уровень 1: полная прогрузка — всё детально"""
        if self.is_node:
            self._draw_node(canvas, scale, offset_x, offset_y)
            return
        box = self._draw_body(canvas, scale, offset_x, offset_y)
        self._draw_caption(canvas, scale, box)
        self._draw_ports(canvas, scale, offset_x, offset_y)

    def _draw_level2_blurry(self, canvas, scale, offset_x, offset_y):
        """Уровень 2: мыльная — цветные прямоугольники, без портов и подписей"""
        if self.is_node:
            px, py = self.x * scale + offset_x, self.y * scale + offset_y
            r = max(2, 4 * scale)
            item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                      fill="gray", outline="", width=0, tags="device")
            self.canvas_items.append(item)
            return
        cfg = self._defaults()
        fill = cfg.get("fill", "lightgray")
        x1, y1, x2, y2 = self.canvas_bbox(scale, offset_x, offset_y)
        shape = canvas.create_oval if self.type == "камера" else canvas.create_rectangle
        item = shape(x1, y1, x2, y2, fill=fill, outline="black", width=1, tags="device")
        self.canvas_items.append(item)

    def _draw_level3_medium(self, canvas, scale, offset_x, offset_y):
        """Уровень 3: неполная + мыльная — серые прямоугольники, без портов"""
        px, py = self.x * scale + offset_x, self.y * scale + offset_y
        if self.is_node:
            r = max(2, 3 * scale)
            item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                      fill="gray", outline="", width=0, tags="device")
            self.canvas_items.append(item)
            return
        w = self.width * scale
        h = self.height * scale
        x1, y1 = px - w / 2, py - h / 2
        x2, y2 = px + w / 2, py + h / 2
        shape = canvas.create_oval if self.type == "камера" else canvas.create_rectangle
        item = shape(x1, y1, x2, y2, fill="lightgray", outline="gray", width=1, tags="device")
        self.canvas_items.append(item)

    def _draw_level4_low(self, canvas, scale, offset_x, offset_y):
        """Уровень 4: минимальная — точки"""
        px, py = self.x * scale + offset_x, self.y * scale + offset_y
        r = max(1, 3 * scale)
        item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                  fill="gray", outline="", width=0, tags="device")
        self.canvas_items.append(item)

    def _draw_level5_minimal(self, canvas, scale, offset_x, offset_y):
        """Уровень 5: вообще минимальная — только крупные объекты"""
        if self.width * scale < 5 and self.height * scale < 5:
            return  # слишком маленький, не рисуем
        px, py = self.x * scale + offset_x, self.y * scale + offset_y
        r = max(1, 2 * scale)
        item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                  fill="darkgray", outline="", width=0, tags="device")
        self.canvas_items.append(item)

    def _draw_minimal(self, canvas, scale, offset_x, offset_y):
        """При scale < 0.15 рисуем только точку"""
        px, py = self.x * scale + offset_x, self.y * scale + offset_y
        r = max(2, 4 * scale)
        item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                  fill="gray", outline="", width=0, tags="device")
        self.canvas_items.append(item)

    def _draw_simple(self, canvas, scale, offset_x, offset_y):
        """При scale < 0.4 рисуем только прямоугольник без портов"""
        if self.is_node:
            px, py = self.x * scale + offset_x, self.y * scale + offset_y
            r = max(2, 4 * scale)
            item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                      fill="gray", outline="", width=0, tags="device")
            self.canvas_items.append(item)
            return

        cfg = self._defaults()
        fill = cfg.get("fill", "lightgray")
        x1, y1, x2, y2 = self.canvas_bbox(scale, offset_x, offset_y)
        shape = canvas.create_oval if self.type == "камера" else canvas.create_rectangle
        item = shape(x1, y1, x2, y2, fill=fill, outline="black", width=1, tags="device")
        self.canvas_items.append(item)

    def _draw_node(self, canvas, scale, offset_x, offset_y):
        p = self.ports[0]
        px, py = p.get_canvas_pos(scale, offset_x, offset_y)
        r = app_settings.settings.get("node_radius", 4) * scale
        node_cfg = app_settings.settings.get("device_defaults", {}).get("узел", {})
        item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                  fill=node_cfg.get("fill", "white"),
                                  outline=node_cfg.get("outline", "black"),
                                  width=2, tags="port")
        p.canvas_items.append(item)
        if self.custom_name and scale > 0.8:
            item = canvas.create_text(px, py + 10 * scale, text=self.custom_name,
                                      font=("Calibri", max(1, int(8 * scale)), "bold"),
                                      fill="black", tags="device_text")
            self.canvas_items.append(item)

    def _draw_body(self, canvas, scale, offset_x, offset_y):
        cfg = self._defaults()
        fill = cfg.get("fill", "lightgray")
        outline = cfg.get("outline", "black")
        width = app_settings.settings.get("device_outline_width", 2)
        x1, y1, x2, y2 = self.canvas_bbox(scale, offset_x, offset_y)
        shape = canvas.create_oval if self.type == "камера" else canvas.create_rectangle
        item = shape(x1, y1, x2, y2, fill=fill, outline=outline, width=width, tags="device")
        self.canvas_items.append(item)
        return x1, y1, x2, y2

    def _draw_caption(self, canvas, scale, box):
        x1, y1, x2, y2 = box
        size = app_settings.settings.get("device_label_size", 10)
        item = canvas.create_text((x1 + x2) / 2, y2 + 15 * scale,
                                  text=self.get_display_name(),
                                  font=("Calibri", max(1, int(size * scale)), "bold"),
                                  fill="black", tags="device_text")
        self.canvas_items.append(item)

    def _draw_ports(self, canvas, scale, offset_x, offset_y):
        r = app_settings.settings.get("port_radius", 5) * scale
        label_size = app_settings.settings.get("port_label_size", 8)
        show_labels = scale > 1.5
        for p in self.ports:
            px, py = p.get_canvas_pos(scale, offset_x, offset_y)
            item = canvas.create_oval(px - r, py - r, px + r, py + r,
                                      fill="white", outline="black", width=2, tags="port")
            p.canvas_items.append(item)
            if show_labels and p.name:
                item = canvas.create_text(px + r + 5, py, text=p.name,
                                          font=("Calibri", max(1, int(label_size * scale))),
                                          fill="black", anchor="w", tags="port_text")
                p.canvas_items.append(item)