# -*- coding: utf-8 -*-
"""Интерфейс и логика сетевого редактора."""

import ast
import copy
import json
import math
import os
import shutil
import sqlite3
import tempfile
import zipfile
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog

from PIL import Image, ImageGrab, ImageTk

import settings as app_settings
from models import Device, Port

try:
    RESAMPLE_BG = Image.Resampling.BILINEAR
except AttributeError:  # Pillow < 9.1
    RESAMPLE_BG = Image.BILINEAR

DEVICE_TYPES = [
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
    ('транзит', 'Транзит'),
]

GENERAL_FIELDS = [
    ("port_radius", "Радиус портов:", int, 5),
    ("node_radius", "Радиус узлов:", int, 4),
    ("line_label_size", "Размер меток линий:", int, 8),
    ("tube_threshold", "Порог трубы (масштаб):", float, 3.0),
    ("line_width", "Ширина линий:", int, 2),
    ("tube_line_width", "Толщина труб:", float, 1.0),
    ("grid_size", "Размер ячейки (логические единицы):", int, 20),
    ("ruler_pixels", "Длина линейки (пиксели) = 1 м:", float, 200),
]

METRIC_FIELDS = [
    ("metric_node_radius", "Радиус узлов метрик:", int, 4),
    ("metric_node_fill", "Цвет заливки узлов:", str, "lightgray"),
    ("metric_node_outline", "Цвет контура узлов:", str, "gray"),
    ("metric_line_width", "Толщина линии метрик:", int, 2),
    ("metric_line_color", "Цвет линии метрик:", str, "gray70"),
]

CANVAS_TAGS = ("line", "device", "device_text", "port", "port_text", "label",
               "bg", "grid", "metric_line", "metric_node", "metric_label")


class NetworkEditor:
    # ==================== ИНИЦИАЛИЗАЦИЯ ====================
    def __init__(self, root):
        self.root = root
        self.root.title("Сетевой редактор")
        self.root.geometry("800x600")

        self._init_state()
        self._init_metric_state()
        self._init_view_state()

        self._build_menu()
        self._build_layout()
        self._bind_shortcuts()
        self._bind_canvas_events()

        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.after_id = None
        self.schedule_refresh()
        self.redraw()

    def _init_state(self):
        self.devices = []
        self.lines = []
        self.highlighted_port = None
        self.copied_line_color = 'blue'
        self.current_project_path = None
        self.temp_dir = None

        self.undo_stack = []
        self.redo_stack = []
        self.max_undo = 20
        self.undo_blocked = False

        self.tool_mode = 'select'
        self.area_start = None
        self.area_rect = None
        self.selected_device_type = None
        self.stay_active = False

        self.grid_enabled = app_settings.settings.get("grid_enabled", True)
        self.grid_size = app_settings.settings.get("grid_size", 20)

        self.dragging_device = None
        self.drag_offset = (0, 0)
        self.clicked_port = None
        self.drag_start_pos = (0, 0)
        self._pending_port = None
        self._drag_started = False
        self._device_moved = False

        self._redraw_job = None
        self._zoom_sync = False

    def _init_metric_state(self):
        self.metric_groups = {
            'ruler': {'devices': [], 'lines': []},
            'angle': {'devices': [], 'lines': []},
            'tape': {'devices': [], 'lines': []},
        }
        self.metric_ruler = None
        self.show_metrics = True
        self.ruler_center = None
        self.ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200)
        self.ruler_data = (self.ruler_px_per_meter, 100)
        self.angle_nodes = []
        self.tape_nodes = []
        self.tape_total_length = 0
        self.metric_tool_active = False
        self.metric_mode = None
        self.dragging_metric_node = None

    def _init_view_state(self):
        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0
        self.drag_start = None
        self.pan_start = None
        self.bg_image_orig = None
        self.bg_image_width = 0
        self.bg_image_height = 0
        self.bg_tile_size = 512
        self.bg_tiles = []
        self.bg_tile_cache = {}

    # ==================== ПОСТРОЕНИЕ UI ====================
    def _build_menu(self):
        self.menu_bar = tk.Menu(self.root)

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

        self.root.config(menu=self.menu_bar)

    def _build_layout(self):
        main_frame = tk.Frame(self.root)
        main_frame.pack(fill=tk.BOTH, expand=True)
        self._build_left_panel(main_frame)
        self._build_canvas(main_frame)

    def _build_left_panel(self, parent):
        left_panel = tk.Frame(parent, width=160, bg="#f0f0f0", relief=tk.RAISED, bd=2)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)
        left_panel.pack_propagate(False)

        left_canvas = tk.Canvas(left_panel, bg="#f0f0f0", highlightthickness=0)
        left_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        inner = tk.Frame(left_canvas, bg="#f0f0f0")
        left_canvas.create_window((0, 0), window=inner, anchor="nw", width=140)
        inner.bind("<Configure>", lambda e: left_canvas.configure(scrollregion=left_canvas.bbox("all")))
        left_canvas.bind("<MouseWheel>", lambda e: left_canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        left_canvas.bind("<Button-4>", lambda e: left_canvas.yview_scroll(-1, "units"))
        left_canvas.bind("<Button-5>", lambda e: left_canvas.yview_scroll(1, "units"))

        self._build_mode_buttons(inner)

        self.devices_panel = tk.Frame(inner, bg="#f0f0f0")
        self.delete_panel = tk.Frame(inner, bg="#f0f0f0")
        self.metrics_panel = tk.Frame(inner, bg="#f0f0f0")
        self.populate_metrics_panel()
        self.populate_devices_panel()
        self.populate_delete_panel()

        self.exit_btn = tk.Button(inner, text="Выход", bg="#ffcccc", width=12,
                                  command=self.exit_current_mode)
        self._build_zoom_panel(inner)

    def _build_mode_buttons(self, parent):
        frame = tk.Frame(parent, bg="#f0f0f0")
        frame.pack(fill=tk.X, pady=5)
        tk.Label(frame, text="Режимы", font=("Arial", 10, "bold"), bg="#f0f0f0").pack()
        tk.Button(frame, text="Устройства", bg="#d0d0d0", width=12,
                  command=self.toggle_devices_panel).pack(pady=2)
        tk.Button(frame, text="Метрики", bg="#d0d0d0", width=12,
                  command=self.toggle_metrics_panel).pack(pady=2)
        tk.Button(frame, text="Удаление", bg="#d0d0d0", width=12,
                  command=self.toggle_delete_panel).pack(pady=2)

    def _build_zoom_panel(self, parent):
        frame = tk.Frame(parent, bg="#f0f0f0")
        frame.pack(fill=tk.X, padx=5, pady=10)
        tk.Label(frame, text="Масштаб:", bg="#f0f0f0").pack()
        self.zoom_scale = tk.Scale(frame, from_=10, to=500, orient=tk.HORIZONTAL,
                                   command=self.on_zoom_scale, length=120)
        self.zoom_scale.set(100)
        self.zoom_scale.pack()
        self.zoom_entry = tk.Entry(frame, width=6)
        self.zoom_entry.insert(0, "100")
        self.zoom_entry.pack(pady=2)
        self.zoom_entry.bind("<Return>", lambda e: self.apply_zoom_from_entry())
        self.zoom_label = tk.Label(frame, text="%", bg="#f0f0f0")
        self.zoom_label.pack()

    def _build_canvas(self, parent):
        right_frame = tk.Frame(parent)
        right_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(right_frame, width=800, height=600, bg='white', cursor='cross')
        self.canvas.pack(fill=tk.BOTH, expand=True)

    def _bind_shortcuts(self):
        self.root.bind('<F11>', self.toggle_fullscreen)
        self.root.bind('<Escape>', self.exit_fullscreen)
        self.root.bind('<Control-z>', self.undo)
        self.root.bind('<Control-y>', self.redo)
        # Перемещение стрелочками
        self.root.bind('<Left>', lambda e: self._move_view(50, 0))
        self.root.bind('<Right>', lambda e: self._move_view(-50, 0))
        self.root.bind('<Up>', lambda e: self._move_view(0, 50))
        self.root.bind('<Down>', lambda e: self._move_view(0, -50))
        self.root.bind('<Shift-Left>', lambda e: self._move_view(-100, 0))
        self.root.bind('<Shift-Right>', lambda e: self._move_view(100, 0))
        self.root.bind('<Shift-Up>', lambda e: self._move_view(0, -100))
        self.root.bind('<Shift-Down>', lambda e: self._move_view(0, 100))
        # Зум на +/-
        self.root.bind('<Key-plus>', lambda e: self._zoom_by_percent(25))
        self.root.bind('<Key-equal>', lambda e: self._zoom_by_percent(25))  # + без Shift
        self.root.bind('<Key-minus>', lambda e: self._zoom_by_percent(-25))

    def _bind_canvas_events(self):
        self.canvas.bind("<Configure>", lambda e: self.request_redraw())
        self.canvas.bind("<Button-1>", self.on_left_click)
        self.canvas.bind("<B1-Motion>", self.on_left_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_left_release)
        self.canvas.bind("<Button-3>", self.on_right_click)
        self.canvas.bind("<B3-Motion>", self.on_right_drag)
        self.canvas.bind("<MouseWheel>", self.on_mousewheel)
        self.canvas.bind("<Button-4>", self.on_mousewheel)
        self.canvas.bind("<Button-5>", self.on_mousewheel)

    # ==================== КООРДИНАТЫ И ПОИСК ====================
    def to_canvas(self, x, y):
        return x * self.scale + self.offset_x, y * self.scale + self.offset_y

    def to_logic(self, cx, cy):
        return (cx - self.offset_x) / self.scale, (cy - self.offset_y) / self.scale

    def snap(self, x, y):
        step = self.grid_size
        return round(x / step) * step, round(y / step) * step

    def _visible_world_rect(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        x0, y0 = self.to_logic(0, 0)
        x1, y1 = self.to_logic(w, h)
        return x0, y0, x1, y1

    def count_node_connections(self, node_dev):
        if not node_dev.is_node or not node_dev.ports:
            return 0
        port = node_dev.ports[0]
        return sum(1 for line in self.lines
                   if line['port1'] is port or line['port2'] is port)

    def find_port_at(self, cx, cy, threshold=None):
        if threshold is None:
            threshold = app_settings.settings.get("port_radius", 5) * self.scale + 3
        t2 = threshold ** 2
        for dev in self.devices:
            for p in dev.ports:
                px, py = p.get_canvas_pos(self.scale, self.offset_x, self.offset_y)
                if (cx - px) ** 2 + (cy - py) ** 2 <= t2:
                    return p
        return None

    def find_device_at(self, cx, cy):
        node_r = app_settings.settings.get("node_radius", 4) * self.scale + 4
        for dev in self.devices:
            if dev.is_node:
                if dev.ports:
                    px, py = dev.ports[0].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
                    if (cx - px) ** 2 + (cy - py) ** 2 <= node_r ** 2:
                        return dev
                continue
            x1, y1, x2, y2 = dev.canvas_bbox(self.scale, self.offset_x, self.offset_y)
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                return dev
        return None

    def find_line_at(self, cx, cy, threshold=10):
        for idx, line in enumerate(self.lines):
            x1, y1 = line['port1'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            x2, y2 = line['port2'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            if self._point_near_segment(cx, cy, x1, y1, x2, y2, threshold):
                return idx
        return None

    def find_label_at(self, cx, cy, threshold=20):
        for idx, line in enumerate(self.lines):
            if not line.get('label', ''):
                continue
            x1, y1 = line['port1'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            x2, y2 = line['port2'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            if (cx - mx) ** 2 + (cy - my) ** 2 <= threshold ** 2:
                return idx
        return None

    def find_metric_node_at(self, cx, cy, threshold=None):
        if not self.show_metrics:
            return None
        if threshold is None:
            threshold = app_settings.settings.get("metric_node_radius", 4) * self.scale + 3
        t2 = threshold ** 2
        for group in self.metric_groups.values():
            for dev in group['devices']:
                if not dev.ports:
                    continue
                px, py = dev.ports[0].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
                if (cx - px) ** 2 + (cy - py) ** 2 <= t2:
                    return dev
        return None

    @staticmethod
    def _point_near_segment(cx, cy, x1, y1, x2, y2, threshold):
        dx, dy = x2 - x1, y2 - y1
        denom = dx * dx + dy * dy
        if denom == 0:
            return False
        t = max(0.0, min(1.0, ((cx - x1) * dx + (cy - y1) * dy) / denom))
        return math.hypot(cx - (x1 + t * dx), cy - (y1 + t * dy)) <= threshold

    # ==================== ПАНЕЛИ ====================
    def populate_devices_panel(self):
        for widget in self.devices_panel.winfo_children():
            widget.destroy()
        tk.Label(self.devices_panel, text="Устройства", font=("Arial", 10, "bold"),
                 bg="#f0f0f0").pack(pady=5)
        for dtype, label in DEVICE_TYPES:
            stay = (dtype == 'узел')
            tk.Button(self.devices_panel, text=label, bg="#e0e0e0",
                      command=lambda t=dtype, s=stay: self.set_device_type(t, s)
                      ).pack(fill=tk.X, padx=5, pady=2)
        tk.Button(self.devices_panel, text="Выбрать (меню)", bg="#d0d0d0",
                  command=lambda: self.set_device_type(None)).pack(fill=tk.X, padx=5, pady=2)

    def populate_delete_panel(self):
        for widget in self.delete_panel.winfo_children():
            widget.destroy()
        tk.Label(self.delete_panel, text="Инструменты удаления", font=("Arial", 10, "bold"),
                 bg="#f0f0f0").pack(pady=5)
        self.btn_select = tk.Button(self.delete_panel, text="Выбрать", bg="#d0d0d0",
                                    command=lambda: self.set_tool_mode('select'))
        self.btn_select.pack(fill=tk.X, padx=5, pady=2)
        self.btn_delete = tk.Button(self.delete_panel, text="Удалить", bg="#ffcccc",
                                    command=lambda: self.set_tool_mode('delete'))
        self.btn_delete.pack(fill=tk.X, padx=5, pady=2)
        self.btn_delete_area = tk.Button(self.delete_panel, text="Удалить область", bg="#ffaaaa",
                                         command=lambda: self.set_tool_mode('delete_area'))
        self.btn_delete_area.pack(fill=tk.X, padx=5, pady=2)

    def populate_metrics_panel(self):
        for w in self.metrics_panel.winfo_children():
            w.destroy()
        tk.Label(self.metrics_panel, text="Метрики", font=("Arial", 10, "bold"),
                 bg="#f0f0f0").pack(pady=5)
        buttons = [
            ("Линейка", "#e0e0e0", self.activate_ruler),
            ("Угол", "#e0e0e0", self.activate_angle),
            ("Рулетка", "#e0e0e0", self.activate_tape),
            ("Скрыть/Показать", "#d0d0d0", self.toggle_metrics_visibility),
            ("Очистить всё", "#ffcccc", lambda: self.clear_metric_tool('all')),
            ("Отмена", "#ffffcc", self.cancel_metric_tool),
        ]
        for text, color, cmd in buttons:
            tk.Button(self.metrics_panel, text=text, bg=color, command=cmd
                      ).pack(fill=tk.X, padx=5, pady=2)

    def _hide_all_panels(self):
        self.devices_panel.pack_forget()
        self.delete_panel.pack_forget()
        self.metrics_panel.pack_forget()

    def toggle_devices_panel(self):
        if self.devices_panel.winfo_ismapped():
            self.devices_panel.pack_forget()
            self.exit_btn.pack_forget()
            self.selected_device_type = None
            self.root.title("Сетевой редактор")
            return
        self._hide_all_panels()
        self.devices_panel.pack(fill=tk.X, padx=5, pady=5)
        self.exit_btn.pack(fill=tk.X, padx=5, pady=2)
        self.tool_mode = 'select'
        self.root.title("Сетевой редактор — режим: устройства")

    def toggle_delete_panel(self):
        if self.delete_panel.winfo_ismapped():
            self.delete_panel.pack_forget()
            self.exit_btn.pack_forget()
            self.tool_mode = 'select'
            self.root.title("Сетевой редактор")
            return
        self._hide_all_panels()
        self.delete_panel.pack(fill=tk.X, padx=5, pady=5)
        self.exit_btn.pack(fill=tk.X, padx=5, pady=2)
        self.selected_device_type = None
        self.root.title("Сетевой редактор — режим: удаление")

    def toggle_metrics_panel(self):
        if self.metrics_panel.winfo_ismapped():
            self.metrics_panel.pack_forget()
            self.exit_btn.pack_forget()
            self.metric_mode = None
            self.metric_tool_active = False
            self.root.title("Сетевой редактор")
            return
        self._hide_all_panels()
        self.metrics_panel.pack(fill=tk.X, padx=5, pady=5)
        self.exit_btn.pack(fill=tk.X, padx=5, pady=2)
        self.tool_mode = 'select'
        self.root.title("Сетевой редактор — режим: метрики")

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

    def toggle_fullscreen(self, event=None):
        is_full = self.root.attributes('-fullscreen')
        self.root.attributes('-fullscreen', not is_full)

    def exit_fullscreen(self, event=None):
        if self.root.attributes('-fullscreen'):
            self.root.attributes('-fullscreen', False)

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
        cursors = {'select': 'cross', 'delete': 'hand2', 'delete_area': 'crosshair'}
        self.canvas.config(cursor=cursors.get(mode, 'cross'))
        self.root.title(f"Сетевой редактор — режим: {mode}")

    # ==================== ОТРИСОВКА ====================
    def request_redraw(self):
        """Отложенная перерисовка: склеивает поток событий мыши в один кадр."""
        if self._redraw_job is not None:
            return
        self._redraw_job = self.canvas.after(12, self._scheduled_redraw)

    def _scheduled_redraw(self):
        self._redraw_job = None
        self.redraw()

    def redraw(self):
        self._clear_canvas()
        if self.bg_image_orig:
            self._draw_background_with_mask()
        elif self.grid_enabled:
            self._draw_grid()
        self._draw_devices()
        self._draw_lines()
        if self.show_metrics:
            self._draw_metrics()

    def _draw_background_with_mask(self):
        """Рисуем белый прямоугольник под фоном, чтобы сетка не просвечивала"""
        canvas_w = self.canvas.winfo_width()
        canvas_h = self.canvas.winfo_height()
        if canvas_w <= 1 or canvas_h <= 1:
            return
    
        # Белый прямоугольник на весь холст
        self.canvas.create_rectangle(0, 0, canvas_w, canvas_h, 
                                 fill="white", outline="", tags="bg")
    
        # Затем изображение поверх
        self._draw_background_image()

    def _draw_background_image(self):
        vx0, vy0, vx1, vy1 = self._visible_world_rect()
        img_left = -self.bg_image_width / 2
        img_top = -self.bg_image_height / 2
        for col, row, tile, x0, y0, x1, y1 in self.bg_tiles:
            wx0, wy0 = img_left + x0, img_top + y0
            wx1, wy1 = img_left + x1, img_top + y1
            if wx0 >= vx1 or wx1 <= vx0 or wy0 >= vy1 or wy1 <= vy0:
                continue
            photo = self._get_tile_photo(col, row, tile, x1 - x0, y1 - y0)
            if photo:
                self.canvas.create_image(wx0 * self.scale + self.offset_x,
                                         wy0 * self.scale + self.offset_y,
                                         anchor="nw", image=photo, tags="bg")

    def _clear_canvas(self):
        for tag in CANVAS_TAGS:
            self.canvas.delete(tag)

    def _draw_grid(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        if w <= 1 or h <= 1:
            return
        step = self.grid_size
        if step <= 0:
            return
        while step * self.scale < 6:      # прореживание: не рисуем «кашу»
            step *= 5
        x0, y0, x1, y1 = self._visible_world_rect()
        x = math.floor(x0 / step) * step
        while x <= x1:
            cx = x * self.scale + self.offset_x
            self.canvas.create_line(cx, 0, cx, h, fill="lightgray", width=1, tags="grid")
            x += step
        y = math.floor(y0 / step) * step
        while y <= y1:
            cy = y * self.scale + self.offset_y
            self.canvas.create_line(0, cy, w, cy, fill="lightgray", width=1, tags="grid")
            y += step

    def _draw_background(self):
        if self.canvas.winfo_width() <= 1:
            return
        vx0, vy0, vx1, vy1 = self._visible_world_rect()
        img_left = -self.bg_image_width / 2
        img_top = -self.bg_image_height / 2
        for col, row, tile, x0, y0, x1, y1 in self.bg_tiles:
            wx0, wy0 = img_left + x0, img_top + y0
            wx1, wy1 = img_left + x1, img_top + y1
            if wx0 >= vx1 or wx1 <= vx0 or wy0 >= vy1 or wy1 <= vy0:
                continue
            photo = self._get_tile_photo(col, row, tile, x1 - x0, y1 - y0)
            if photo:
                self.canvas.create_image(wx0 * self.scale + self.offset_x,
                                         wy0 * self.scale + self.offset_y,
                                         anchor="nw", image=photo, tags="bg")

    def _get_tile_photo(self, col, row, tile, tw, th):
        key = (col, row, round(self.scale, 2))
        if key in self.bg_tile_cache:
            return self.bg_tile_cache[key]
        w = int(tw * self.scale + 0.5)
        h = int(th * self.scale + 0.5)
        photo = None
        if w > 1 and h > 1 and w < 8000 and h < 8000:
            photo = ImageTk.PhotoImage(tile.resize((w, h), RESAMPLE_BG))
        self.bg_tile_cache[key] = photo
        if len(self.bg_tile_cache) > 160:
            for old in list(self.bg_tile_cache)[:40]:
                self.bg_tile_cache.pop(old, None)
        return photo

    def _draw_devices(self):
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        margin = 120 * self.scale + 40
        for dev in self.devices:
            x1, y1, x2, y2 = dev.canvas_bbox(self.scale, self.offset_x, self.offset_y, margin)
            if x2 < 0 or x1 > w or y2 < 0 or y1 > h:
                dev.canvas_items.clear()
                continue
            dev.draw(self.canvas, self.scale, self.offset_x, self.offset_y)
        if self.highlighted_port and self.highlighted_port.canvas_items:
            self.canvas.itemconfig(self.highlighted_port.canvas_items[0], outline='red', width=3)

    def _draw_lines(self):
        cfg = app_settings.settings
        ctx = {
            'tube_threshold': cfg.get("tube_threshold", 0.5),
            'width': cfg.get("line_width", 2),
            'label_size': cfg.get("line_label_size", 8),
            'tube_gap': cfg.get("tube_line_width", 3),
        }
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        
        # LOD: при сильном отдалении упрощаем линии
        if self.scale < 0.2:
            self._draw_lines_minimal(ctx, w, h)
            return
        
        for line in self.lines:
            x1, y1 = line['port1'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            x2, y2 = line['port2'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            if (max(x1, x2) < 0 or min(x1, x2) > w or
                    max(y1, y2) < 0 or min(y1, y2) > h):
                continue
            self._draw_single_line(line, x1, y1, x2, y2, ctx)

    def _draw_lines_minimal(self, ctx, w, h):
        """При scale < 0.2 рисуем линии без труб и меток"""
        width = max(1, ctx['width'] * self.scale)
        for line in self.lines:
            x1, y1 = line['port1'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            x2, y2 = line['port2'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            if (max(x1, x2) < 0 or min(x1, x2) > w or
                    max(y1, y2) < 0 or min(y1, y2) > h):
                continue
            self.canvas.create_line(x1, y1, x2, y2,
                                    fill=line.get('color', 'blue'), width=width,
                                    capstyle=tk.ROUND, tags="line")

    def _draw_single_line(self, line, x1, y1, x2, y2, ctx):
        label = line.get('label', '')
        if self.scale > ctx['tube_threshold'] and label:
            length = math.hypot(x2 - x1, y2 - y1)
            if length > 0:
                self._draw_tube_line(line, x1, y1, x2, y2, length, ctx)
                return
        self._draw_plain_line(line, x1, y1, x2, y2, ctx['width'])

    def _draw_plain_line(self, line, x1, y1, x2, y2, width):
        self.canvas.create_line(x1, y1, x2, y2,
                                fill=line.get('color', 'blue'), width=width,
                                dash=line.get('dash') or (),
                                capstyle=tk.ROUND, joinstyle=tk.ROUND, tags="line")

    def _draw_tube_line(self, line, x1, y1, x2, y2, length, ctx):
        offset = ctx['tube_gap'] * self.scale
        nx = -(y2 - y1) / length * offset
        ny = (x2 - x1) / length * offset
        color = line.get('color', 'blue')
        dash = line.get('dash') or ()
        for sign in (1, -1):
            self.canvas.create_line(x1 + sign * nx, y1 + sign * ny,
                                    x2 + sign * nx, y2 + sign * ny,
                                    fill=color, width=ctx['width'], dash=dash,
                                    capstyle=tk.ROUND, joinstyle=tk.ROUND, tags="line")
        self._draw_line_label(line['label'], x1, y1, x2, y2, ctx['label_size'])

    def _draw_line_label(self, text, x1, y1, x2, y2, label_size):
        angle = -math.degrees(math.atan2(y2 - y1, x2 - x1))
        if angle > 90:
            angle -= 180
        elif angle < -90:
            angle += 180
        self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=text,
                                font=("Calibri", max(6, int(label_size * self.scale)), "bold"),
                                fill="black", angle=angle, tags="label")

    def _draw_metrics(self):
        for group in self.metric_groups.values():
            self._draw_metric_group(group)
        self._draw_tape_total()

    def _draw_metric_group(self, group):
        cfg = app_settings.settings
        r = cfg.get("metric_node_radius", 4) * self.scale
        fill = cfg.get("metric_node_fill", "lightgray")
        outline = cfg.get("metric_node_outline", "gray")
        lw = cfg.get("metric_line_width", 2)
        color = cfg.get("metric_line_color", "gray70")

        for dev in group['devices']:
            for p in dev.ports:
                px, py = p.get_canvas_pos(self.scale, self.offset_x, self.offset_y)
                self.canvas.create_oval(px - r, py - r, px + r, py + r,
                                        fill=fill, outline=outline, width=1, tags="metric_node")
        for line in group['lines']:
            x1, y1 = line['port1'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            x2, y2 = line['port2'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            self.canvas.create_line(x1, y1, x2, y2, fill=color, width=lw,
                                    dash=(2, 2), tags="metric_line")
            if line.get('label'):
                self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=line['label'],
                                        font=("Times", 10, "bold"), fill="black", tags="metric_label")

    def _draw_tape_total(self):
        devices = self.metric_groups['tape']['devices']
        total = getattr(self, 'tape_total_length', 0)
        if len(devices) < 2 or total <= 0:
            return
        x1, y1 = devices[0].ports[0].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
        x2, y2 = devices[-1].ports[0].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
        self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 20,
                                text=f"Общая длина: {total:.2f} м",
                                font=("Times", 10, "bold"), fill="black", tags="metric_label")

    def schedule_refresh(self):
        self.after_id = self.root.after(15000, self.periodic_refresh)

    def periodic_refresh(self):
        if self.bg_image_orig is not None and len(self.bg_tile_cache) > 120:
            self.bg_tile_cache.clear()
            self.request_redraw()
        self.schedule_refresh()

    # ==================== МАСШТАБ ====================
    def _sync_zoom_widgets(self, percent):
        self._zoom_sync = True
        try:
            self.zoom_scale.set(percent)
            self.zoom_entry.delete(0, tk.END)
            self.zoom_entry.insert(0, str(percent))
            self.zoom_label.config(text=f"{percent}%")
        finally:
            self._zoom_sync = False

    def on_zoom_scale(self, value):
        if self._zoom_sync:
            return
        self.apply_zoom_centered(int(float(value)))

    def apply_zoom_centered(self, percent):
        new_scale = percent / 100.0
        if new_scale == self.scale:
            return
        cw = self.canvas.winfo_width() / 2
        ch = self.canvas.winfo_height() / 2
        lx, ly = self.to_logic(cw, ch)
        self.scale = new_scale
        self.offset_x = cw - lx * self.scale
        self.offset_y = ch - ly * self.scale
        self._sync_zoom_widgets(percent)
        self.bg_tile_cache.clear()
        self.update_metric_labels()
        self.redraw()

    def apply_zoom_from_entry(self):
        try:
            val = int(self.zoom_entry.get())
        except ValueError:
            return
        self.apply_zoom_centered(max(10, min(2000, val)))

    def on_mousewheel(self, event):
        num = getattr(event, 'num', 0)
        delta = getattr(event, 'delta', 0)
        if num == 5 or delta < 0:
            factor = 0.9
        elif num == 4 or delta > 0:
            factor = 1.1
        else:
            return
        lx, ly = self.to_logic(event.x, event.y)
        self.scale = max(0.1, min(5.0, self.scale * factor))
        nx, ny = self.to_canvas(lx, ly)
        self.offset_x += event.x - nx
        self.offset_y += event.y - ny
        self._sync_zoom_widgets(int(self.scale * 100))
        self.bg_tile_cache.clear()
        self.update_metric_labels()
        self.request_redraw()

    def set_scale_from_real_size(self):
        if not self.metric_ruler:
            messagebox.showwarning("Предупреждение", "Сначала создайте линейку на холсте.")
            return
        real_cm_str = simpledialog.askstring(
            "Калибровка масштаба", "Введите реальную длину в сантиметрах (например, 1130):",
            parent=self.root)
        if not real_cm_str:
            return
        try:
            real_cm = float(real_cm_str.replace(',', '.'))
        except ValueError:
            messagebox.showerror("Ошибка", "Введите число")
            return
        if real_cm <= 0:
            messagebox.showerror("Ошибка", "Длина должна быть положительной")
            return
        nodes = self.metric_ruler['nodes']
        if len(nodes) != 2:
            messagebox.showerror("Ошибка", "Линейка должна иметь два узла")
            return
        x1, y1 = nodes[0].ports[0].get_abs_pos()
        x2, y2 = nodes[1].ports[0].get_abs_pos()
        length_logic = math.hypot(x2 - x1, y2 - y1)
        if length_logic <= 0:
            messagebox.showerror("Ошибка", "Линейка имеет нулевую длину")
            return
        ruler_px = (length_logic * 100) / real_cm
        app_settings.settings["ruler_pixels"] = ruler_px
        app_settings.save_settings(app_settings.settings)
        self.ruler_px_per_meter = ruler_px
        self.ruler_data = (length_logic, 100)
        self.update_metric_labels()
        self.redraw()
        messagebox.showinfo("Успех",
                            f"Масштаб откалиброван: {ruler_px:.2f} пикселей на метр.\n"
                            f"Линейка: {length_logic:.0f} px = {real_cm:.1f} см.")

    # ==================== UNDO / REDO ====================
    def push_undo(self):
        if self.undo_blocked:
            return
        # один deepcopy — сохраняет связь «линия ↔ порт устройства»
        state = copy.deepcopy((self.devices, self.lines))
        self.undo_stack.append(state)
        if len(self.undo_stack) > self.max_undo:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def undo(self, event=None):
        if not self.undo_stack:
            return
        self.redo_stack.append(copy.deepcopy((self.devices, self.lines)))
        devices_data, lines_data = self.undo_stack.pop()
        self._restore(devices_data, lines_data)

    def redo(self, event=None):
        if not self.redo_stack:
            return
        self.undo_stack.append(copy.deepcopy((self.devices, self.lines)))
        devices_data, lines_data = self.redo_stack.pop()
        self._restore(devices_data, lines_data)

    def _restore(self, devices_data, lines_data):
        self.undo_blocked = True
        try:
            self.restore_state(devices_data, lines_data)
        finally:
            self.undo_blocked = False
        self.redraw()

    def restore_state(self, devices_data, lines_data):
        self.devices = devices_data
        self.lines = lines_data
        self.highlighted_port = None
        self.dragging_metric_node = None
        self.dragging_device = None
        self.clicked_port = None
        self._pending_port = None
        self._drag_started = False
        self._device_moved = False

    # ==================== ЛКМ: НАЖАТИЕ ====================
    def on_left_click(self, event):
        self._reset_click_state()
        if self.tool_mode == 'delete':
            self._handle_delete_click(event)
            return
        if self.tool_mode == 'delete_area':
            self._start_area_selection(event)
            return
        metric_node = self.find_metric_node_at(event.x, event.y)
        if metric_node:
            self._start_metric_node_drag(event, metric_node)
            return
        if self.metric_tool_active and self.metric_mode:
            self._handle_metric_click(event)
            return
        port = self.find_port_at(event.x, event.y)
        if port:
            self._handle_port_click(port)
            return
        dev = self.find_device_at(event.x, event.y)
        if dev:
            self._start_device_drag(event, dev)
            return
        if self.selected_device_type is not None:
            self._handle_device_creation(event)
            return
        self.pan_start = (event.x, event.y)
        self._reset_click_state()
        
        if self.tool_mode == 'delete':
            self._handle_delete_click(event)
            return
        if self.tool_mode == 'delete_area':
            self._start_area_selection(event)
            return

        metric_node = self.find_metric_node_at(event.x, event.y)
        if metric_node:
            self._start_metric_node_drag(event, metric_node)
            return

        if self.metric_tool_active and self.metric_mode:
            self._handle_metric_click(event)
            return

        port = self.find_port_at(event.x, event.y)
        if port:
            self._handle_port_click(port)
            return

        dev = self.find_device_at(event.x, event.y)
        if dev:
            self._start_device_drag(event, dev)
            return

        if self.selected_device_type is not None:
            self._handle_device_creation(event)
            return

        self.pan_start = (event.x, event.y)

    def _reset_click_state(self):
        self.clicked_port = None
        self.pan_start = None
        self._pending_port = None
        self._drag_started = False
        self._device_moved = False

    def _handle_delete_click(self, event):
        dev = self.find_device_at(event.x, event.y)
        if dev:
            self.delete_device(dev)
            return
        lidx = self.find_line_at(event.x, event.y)
        if lidx is not None:
            self.delete_line(lidx)

    def _start_area_selection(self, event):
        if self.area_rect:
            self.canvas.delete(self.area_rect)
            self.area_rect = None
        self.area_start = (event.x, event.y)

    def _start_metric_node_drag(self, event, node):
        self.dragging_metric_node = node
        cx, cy = self.to_canvas(node.x, node.y)
        self.drag_offset = (event.x - cx, event.y - cy)

    def _start_device_drag(self, event, dev):
        self.dragging_device = dev
        cx, cy = self.to_canvas(dev.x, dev.y)
        self.drag_offset = (event.x - cx, event.y - cy)

    def _handle_metric_click(self, event):
        x, y = self.to_logic(event.x, event.y)
        if self.metric_mode == 'ruler':
            self._create_ruler(*self.snap(x, y) if self.grid_enabled else (x, y))
        elif self.metric_mode == 'angle':
            self._create_angle_node(x, y)
        elif self.metric_mode == 'tape':
            self._create_tape_node(*self.snap(x, y) if self.grid_enabled else (x, y))

    def _handle_port_click(self, port):
        self._pending_port = port
        if self.highlighted_port and self.highlighted_port is not port:
            self._connect_highlighted_to(port)
        elif self.highlighted_port is port:
            self.highlighted_port = None
            self._pending_port = None
            self.redraw()
        else:
            self.clicked_port = port

    def _connect_highlighted_to(self, port):
        first = self.highlighted_port
        exists = any((l['port1'] is first and l['port2'] is port) or
                     (l['port1'] is port and l['port2'] is first) for l in self.lines)
        if not exists:
            if not self._nodes_allow_connection(first, port):
                self.highlighted_port = None
                self._pending_port = None
                self.redraw()
                return
            self.lines.append({'port1': first, 'port2': port,
                               'color': self.copied_line_color, 'dash': None, 'label': ''})
            self.push_undo()
        self.highlighted_port = None
        self._pending_port = None
        self.redraw()

    def _nodes_allow_connection(self, *ports):
        for p in ports:
            if p.device.is_node and self.count_node_connections(p.device) >= 4:
                messagebox.showwarning("Ограничение", "У узла не может быть больше 4 подключений")
                return False
        return True

    def _handle_device_creation(self, event):
        x, y = self.to_logic(event.x, event.y)
        self.choose_ports(self.selected_device_type, x, y)
        if not self.stay_active:
            self.selected_device_type = None
            self.root.title("Сетевой редактор")

    # ==================== ЛКМ: ПЕРЕТАСКИВАНИЕ ====================
    def on_left_drag(self, event):
        if self.tool_mode == 'delete_area' and self.area_start:
            self._drag_area_rect(event)
            return
        if self.tool_mode != 'select':
            return
        if self.dragging_metric_node:
            self._drag_metric_node(event)
            return

        if self._pending_port is not None:
            self._pending_port = None
            self._drag_started = True

        if self.clicked_port and self.clicked_port.device.is_node and not self.dragging_device:
            self.highlighted_port = None
            self._start_device_drag(event, self.clicked_port.device)

        if self.dragging_device:
            self._drag_device(event)
            return
        if self.pan_start:
            self._pan_canvas(event)

    def _drag_area_rect(self, event):
        x0, y0 = self.area_start
        if self.area_rect:
            self.canvas.coords(self.area_rect, x0, y0, event.x, event.y)
        else:
            self.area_rect = self.canvas.create_rectangle(x0, y0, event.x, event.y,
                                                          outline='red', dash=(4, 4), width=2)

    def _drag_metric_node(self, event):
        node = self.dragging_metric_node
        node.x, node.y = self.to_logic(event.x - self.drag_offset[0], event.y - self.drag_offset[1])
        if self.metric_ruler and node in self.metric_ruler['nodes']:
            n1, n2 = self.metric_ruler['nodes']
            self.ruler_center = ((n1.x + n2.x) / 2, (n1.y + n2.y) / 2)
        self.update_metric_labels()
        self.request_redraw()

    def _drag_device(self, event):
        dev = self.dragging_device
        dev.x, dev.y = self.to_logic(event.x - self.drag_offset[0], event.y - self.drag_offset[1])
        self._device_moved = True
        self.request_redraw()

    def _pan_canvas(self, event):
        self.offset_x += event.x - self.pan_start[0]
        self.offset_y += event.y - self.pan_start[1]
        self.pan_start = (event.x, event.y)
        self.request_redraw()

    # ==================== ЛКМ: ОТПУСКАНИЕ ====================
    def on_left_release(self, event):
        if self.tool_mode == 'delete_area' and self.area_start:
            self._finish_area_delete(event)
            return
        if self.tool_mode == 'select':
            self._finish_device_drag()
            self._finish_port_drag()
            self._finish_metric_node_drag()
        self._reset_drag_state()

    def _finish_device_drag(self):
        dev = self.dragging_device
        if not dev:
            return
        if self.grid_enabled:
            self._snap_device(dev)
        if self._device_moved:
            self.push_undo()
        self.redraw()

    def _snap_device(self, dev):
        step = self.grid_size
        if dev.is_node:
            dev.x, dev.y = self.snap(dev.x, dev.y)
        else:
            left = round((dev.x - dev.width / 2) / step) * step
            top = round((dev.y - dev.height / 2) / step) * step
            dev.x = left + dev.width / 2
            dev.y = top + dev.height / 2

    def _finish_port_drag(self):
        if self._pending_port is not None and not self._drag_started:
            self.highlighted_port = self._pending_port
            self.redraw()
        elif self._drag_started:
            self.highlighted_port = None

    def _finish_metric_node_drag(self):
        node = self.dragging_metric_node
        if node and self.grid_enabled:
            node.x, node.y = self.snap(node.x, node.y)
            self.update_metric_labels()
            self.redraw()

    def _reset_drag_state(self):
        self.dragging_device = None
        self.clicked_port = None
        self.pan_start = None
        self._pending_port = None
        self._drag_started = False
        self._device_moved = False
        self.dragging_metric_node = None

    def _finish_area_delete(self, event):
        x0, y0 = self.area_start
        left, right = min(x0, event.x), max(x0, event.x)
        top, bottom = min(y0, event.y), max(y0, event.y)

        for dev in [d for d in self.devices if self._device_in_area(d, left, right, top, bottom)]:
            self.delete_device(dev)

        doomed = [i for i, l in enumerate(self.lines)
                  if self._line_in_area(l, left, right, top, bottom)]
        if doomed:
            for i in reversed(doomed):
                del self.lines[i]
            self.push_undo()

        if self.area_rect:
            self.canvas.delete(self.area_rect)
        self.area_rect = None
        self.area_start = None
        self.redraw()

    def _device_in_area(self, dev, left, right, top, bottom):
        if dev.is_node:
            cx, cy = self.to_canvas(dev.x, dev.y)
            return left <= cx <= right and top <= cy <= bottom
        x1, y1, x2, y2 = dev.canvas_bbox(self.scale, self.offset_x, self.offset_y)
        return left <= x1 and right >= x2 and top <= y1 and bottom >= y2

    def _line_in_area(self, line, left, right, top, bottom):
        x1, y1 = line['port1'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
        x2, y2 = line['port2'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
        return (left <= x1 <= right and top <= y1 <= bottom and
                left <= x2 <= right and top <= y2 <= bottom)

    # ==================== ПКМ ====================
    def on_right_click(self, event):
        if self._ruler_hit(event):
            self.show_ruler_menu(event)
            return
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

    def _ruler_hit(self, event):
        if not self.metric_ruler:
            return False
        r2 = (20 * self.scale) ** 2
        for node in self.metric_ruler['nodes']:
            px, py = node.ports[0].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
            if (event.x - px) ** 2 + (event.y - py) ** 2 <= r2:
                return True
        line = self.metric_ruler['line']
        x1, y1 = line['port1'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
        x2, y2 = line['port2'].get_canvas_pos(self.scale, self.offset_x, self.offset_y)
        return self._point_near_segment(event.x, event.y, x1, y1, x2, y2, 15)

    def on_right_drag(self, event):
        pass

    # ==================== КОНТЕКСТНЫЕ МЕНЮ ====================
    def show_ruler_menu(self, event):
        if not self.metric_ruler:
            return
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Изменить длину (пиксели)", command=self.edit_ruler_size)
        menu.add_command(label="Удалить линейку", command=lambda: self.clear_metric_tool('ruler'))
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(event.x_root, event.y_root)

    def show_port_menu(self, x, y, port):
        menu = tk.Menu(self.root, tearoff=0)
        has_lines = any(l['port1'] is port or l['port2'] is port for l in self.lines)
        if has_lines:
            menu.add_command(label="Удалить все линии на порту",
                             command=lambda: self.delete_lines_for_port(port))
        else:
            menu.add_command(label="Нет линий", state=tk.DISABLED)
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(x, y)

    def show_device_menu(self, x, y, dev):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label=f"Удалить {dev.get_display_name()}",
                         command=lambda: self.delete_device(dev))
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

    def create_device_at(self, x, y):
        menu = tk.Menu(self.root, tearoff=0)
        for dtype, label in DEVICE_TYPES:
            menu.add_command(label=label, command=lambda t=dtype: self.choose_ports(t, x, y))
        menu.post(self.root.winfo_pointerx(), self.root.winfo_pointery())

    # ==================== ДЕЙСТВИЯ С УСТРОЙСТВАМИ ====================
    def choose_ports(self, dev_type, x, y):
        if dev_type not in Device.GRID_TYPES:
            self.add_device(x, y, dev_type, 0)
            return
        num_ports = self._ask_port_count()
        if num_ports is None:
            return
        rows = self._ask_row_count(num_ports)
        if rows is None:
            return
        self.add_device(x, y, dev_type, num_ports, rows)

    def _ask_port_count(self):
        while True:
            s = simpledialog.askstring("Количество портов",
                                       "Введите количество портов (4-128):", parent=self.root)
            if s is None:
                return None
            if not s.isdigit():
                messagebox.showerror("Ошибка", "Введите число")
                continue
            n = int(s)
            if not 4 <= n <= 128:
                messagebox.showerror("Ошибка", "Количество портов должно быть от 4 до 128")
                continue
            return n

    def _ask_row_count(self, num_ports):
        while True:
            s = simpledialog.askstring("Количество строк",
                                       f"Введите количество строк (делитель {num_ports}):",
                                       parent=self.root)
            if s is None:
                return None
            if not s.isdigit():
                messagebox.showerror("Ошибка", "Введите число")
                continue
            rows = int(s)
            if rows < 1:
                messagebox.showerror("Ошибка", "Количество строк должно быть >= 1")
                continue
            if num_ports % rows != 0:
                messagebox.showerror("Ошибка",
                                     f"Количество портов {num_ports} не делится на {rows} строк "
                                     f"без остатка. Попробуйте снова.")
                continue
            return rows

    def add_device(self, x, y, dev_type, num_ports, rows=None):
        self.devices.append(Device(x, y, dev_type, num_ports, rows))
        self.push_undo()
        self.redraw()

    def delete_device(self, dev):
        ports = set(dev.ports)
        self.lines = [l for l in self.lines
                      if l['port1'] not in ports and l['port2'] not in ports]
        if dev in self.devices:
            self.devices.remove(dev)
        if self.highlighted_port and self.highlighted_port.device is dev:
            self.highlighted_port = None
        self.push_undo()
        self.redraw()

    def change_device_name(self, dev):
        if dev.type in Device.FIXED_NAME_TYPES:
            messagebox.showinfo("Инфо", "Название этого устройства нельзя изменить")
            return
        new_name = simpledialog.askstring(
            "Изменить название", "Введите дополнительное название (или оставьте пустым):",
            parent=self.root)
        if new_name is not None:
            dev.custom_name = new_name.strip()
            self.push_undo()
            self.redraw()

    def rotate_device(self, dev):
        dev.rotate()
        self.push_undo()
        self.redraw()

    # ---------- диалог размера ----------
    def resize_device(self, dev):
        if dev.is_node:
            messagebox.showinfo("Инфо", "Узел нельзя изменить")
            return
        units = app_settings.settings.get("units", "px")
        ruler_px = app_settings.settings.get("ruler_pixels", 200) or 200
        cm_to_px = ruler_px / 100.0

        dialog = tk.Toplevel(self.root)
        dialog.title("Изменение размера устройства")
        dialog.geometry("340x300")
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.focus_force()

        entries = self._build_resize_fields(dialog, dev, units, cm_to_px)
        tk.Button(dialog, text="Применить",
                  command=lambda: self._apply_resize(dev, entries, units, cm_to_px, dialog)
                  ).grid(row=entries['row'], column=0, columnspan=2, pady=10)
        dialog.wait_window()

    def _build_resize_fields(self, dialog, dev, units, cm_to_px):
        def to_unit(px):
            return px / cm_to_px if units == "cm" else px

        def fmt(value):
            return f"{value:.2f}" if units == "cm" else str(int(value))

        entries = {}
        row = 0
        for key, label, value in (('w', f"Ширина ({units}):", to_unit(dev.width or 80)),
                                  ('h', f"Высота ({units}):", to_unit(dev.height or 40))):
            tk.Label(dialog, text=label).grid(row=row, column=0, padx=5, pady=5, sticky='e')
            e = tk.Entry(dialog, width=10)
            e.insert(0, fmt(value))
            e.grid(row=row, column=1, padx=5, pady=5)
            entries[key] = e
            row += 1

        tk.Label(dialog, text="Радиус портов:").grid(row=row, column=0, padx=5, pady=5, sticky='e')
        e = tk.Entry(dialog, width=10)
        radius = (dev.user_port_radius if dev.user_port_radius is not None
                  else app_settings.settings.get("port_radius", 5))
        e.insert(0, str(float(radius)))
        e.grid(row=row, column=1, padx=5, pady=5)
        entries['radius'] = e
        row += 1

        entries['gap'] = None
        if dev.type in Device.GRID_TYPES:
            tk.Label(dialog, text="Расст. между портами:").grid(row=row, column=0, padx=5, pady=5, sticky='e')
            e = tk.Entry(dialog, width=10)
            gap = dev.user_gap if dev.user_gap is not None else app_settings.settings.get("port_gap", 6)
            e.insert(0, str(float(gap)))
            e.grid(row=row, column=1, padx=5, pady=5)
            entries['gap'] = e
            row += 1

        entries['row'] = row
        return entries

    def _apply_resize(self, dev, entries, units, cm_to_px, dialog):
        try:
            w_txt = entries['w'].get().strip().replace(',', '.')
            h_txt = entries['h'].get().strip().replace(',', '.')
            if not w_txt or not h_txt:
                messagebox.showerror("Ошибка", "Введите числа")
                return
            w, h = float(w_txt), float(h_txt)
            if units == "cm":
                w_px, h_px = int(round(w * cm_to_px)), int(round(h * cm_to_px))
            else:
                w_px, h_px = int(round(w)), int(round(h))
            if not (5 <= w_px <= 50000 and 5 <= h_px <= 50000):
                messagebox.showerror("Ошибка", "Размеры должны быть от 5 до 50000 пикселей")
                return

            radius_txt = entries['radius'].get().strip().replace(',', '.')
            if radius_txt:
                radius = float(radius_txt)
                if radius < 0:
                    messagebox.showerror("Ошибка", "Радиус портов должен быть >= 0")
                    return
                dev.user_port_radius = radius

            if entries['gap'] is not None:
                gap_txt = entries['gap'].get().strip().replace(',', '.')
                if gap_txt:
                    gap = float(gap_txt)
                    if gap < 0:
                        messagebox.showerror("Ошибка", "Расстояние между портами должно быть >= 0")
                        return
                    dev.user_gap = gap

            dev.set_size(w_px, h_px)   # пересчёт портов уже с новым радиусом/зазором
            self.push_undo()
            self.redraw()
            dialog.destroy()
        except ValueError as e:
            messagebox.showerror("Ошибка", f"Введите корректные числа: {e}")

    # ==================== ДЕЙСТВИЯ С ЛИНИЯМИ ====================
    def delete_lines_for_port(self, port):
        self.lines = [l for l in self.lines if l['port1'] is not port and l['port2'] is not port]
        self.push_undo()
        self.redraw()

    def delete_line(self, lidx):
        del self.lines[lidx]
        self.push_undo()
        self.redraw()

    def change_line_color(self, lidx):
        color = colorchooser.askcolor(title="Выберите цвет линии", parent=self.root)
        if color and color[1]:
            self.lines[lidx]['color'] = color[1]
            self.push_undo()
            self.redraw()

    def copy_line_color(self, lidx):
        self.copied_line_color = self.lines[lidx].get('color', 'blue')
        messagebox.showinfo("Успех", f"Цвет скопирован: {self.copied_line_color}")

    def paste_line_color(self, lidx):
        if self.copied_line_color is None:
            messagebox.showinfo("Инфо", "Сначала скопируйте цвет с другой линии")
            return
        self.lines[lidx]['color'] = self.copied_line_color
        self.push_undo()
        self.redraw()

    def change_line_dash(self, lidx):
        menu = tk.Menu(self.root, tearoff=0)
        for label, dash in (("Сплошная", None), ("Пунктир (короткий)", (4, 4)),
                            ("Пунктир (длинный)", (8, 4)), ("Точка-тире", (2, 4, 8, 4)),
                            ("Точки", (2, 4))):
            menu.add_command(label=label, command=lambda d=dash: self.set_dash(lidx, d))
        menu.add_separator()
        menu.add_command(label="Отмена", command=menu.destroy)
        menu.post(self.root.winfo_pointerx(), self.root.winfo_pointery())

    def set_dash(self, lidx, dash):
        self.lines[lidx]['dash'] = dash
        self.push_undo()
        self.redraw()

    def set_line_label(self, lidx):
        text = simpledialog.askstring("Название линии", "Введите текст метки:", parent=self.root)
        if text is not None:
            self.lines[lidx]['label'] = text.strip()
            self.push_undo()
            self.redraw()

    def clear_line_label(self, lidx):
        self.lines[lidx]['label'] = ''
        self.push_undo()
        self.redraw()

    # ==================== МЕТРИКИ ====================
    def activate_ruler(self):
        if self.metric_mode == 'ruler' and self.metric_tool_active:
            self.cancel_metric_tool()
            self.ruler_center = None
            return
        self.metric_mode = 'ruler'
        self.metric_tool_active = True
        self.metric_groups['ruler'] = {'devices': [], 'lines': []}
        self.metric_ruler = None
        self.ruler_center = None
        ruler_px = app_settings.settings.get("ruler_pixels", 200)
        self.ruler_data = (ruler_px, 100)
        self.ruler_px_per_meter = ruler_px
        self.root.title("Сетевой редактор — Линейка (кликните на холсте)")

    def activate_angle(self):
        if self.metric_mode == 'angle' and self.metric_tool_active:
            self.cancel_metric_tool()
            return
        self.metric_mode = 'angle'
        self.metric_tool_active = True
        self.angle_nodes = []
        self.metric_groups['angle'] = {'devices': [], 'lines': []}
        self.root.title("Сетевой редактор — Угол (кликните 3 точки)")

    def activate_tape(self):
        if self.metric_mode == 'tape' and self.metric_tool_active:
            self.cancel_metric_tool()
            return
        self.metric_mode = 'tape'
        self.metric_tool_active = True
        self.tape_nodes = []
        self.metric_groups['tape'] = {'devices': [], 'lines': []}
        self.ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200)
        self.root.title("Сетевой редактор — Рулетка (кликайте для добавления точек)")

    def cancel_metric_tool(self):
        self.metric_mode = None
        self.metric_tool_active = False
        self.root.title("Сетевой редактор")

    def _create_ruler(self, x, y):
        self.ruler_center = (x, y)
        length_px, _ = self.ruler_data
        half = (length_px / self.scale) / 2
        node1 = Device(x - half, y, "узел", 0)
        node2 = Device(x + half, y, "узел", 0)
        cm = length_px * (100 / app_settings.settings.get("ruler_pixels", 200))
        line = {'port1': node1.ports[0], 'port2': node2.ports[0],
                'label': f"{length_px:.0f} px / {cm:.1f} см"}
        self.metric_groups['ruler']['devices'] = [node1, node2]
        self.metric_groups['ruler']['lines'] = [line]
        self.metric_ruler = {'nodes': [node1, node2], 'line': line}
        self.cancel_metric_tool()
        self.redraw()

    def _create_angle_node(self, x, y):
        node = Device(x, y, "узел", 0)
        self.angle_nodes.append(node)
        self.metric_groups['angle']['devices'].append(node)
        if len(self.angle_nodes) == 3:
            n1, n2, n3 = self.angle_nodes
            lines = self.metric_groups['angle']['lines']
            lines.append({'port1': n1.ports[0], 'port2': n2.ports[0], 'label': ''})
            lines.append({'port1': n2.ports[0], 'port2': n3.ports[0], 'label': ''})
            self.recalculate_angle_labels()
            self.cancel_metric_tool()
        self.redraw()

    def _create_tape_node(self, x, y):
        node = Device(x, y, "узел", 0)
        self.tape_nodes.append(node)
        self.metric_groups['tape']['devices'].append(node)
        if len(self.tape_nodes) >= 2:
            prev, curr = self.tape_nodes[-2], self.tape_nodes[-1]
            length_px = math.hypot(curr.x - prev.x, curr.y - prev.y) * self.scale
            meters = length_px / (self.ruler_px_per_meter or 200)
            self.metric_groups['tape']['lines'].append(
                {'port1': prev.ports[0], 'port2': curr.ports[0], 'label': f"{meters:.2f} м"})
            self.update_total_tape_length()
        self.redraw()

    def clear_metric_tool(self, tool_name):
        if tool_name in self.metric_groups:
            self.metric_groups[tool_name] = {'devices': [], 'lines': []}
            if tool_name == 'ruler':
                self.metric_ruler = None
            elif tool_name == 'angle':
                self.angle_nodes = []
            elif tool_name == 'tape':
                self.tape_nodes = []
                self.tape_total_length = 0
        else:
            for key in self.metric_groups:
                self.metric_groups[key] = {'devices': [], 'lines': []}
            self.metric_ruler = None
            self.angle_nodes = []
            self.tape_nodes = []
            self.tape_total_length = 0
        self.redraw()

    def toggle_metrics_visibility(self):
        self.show_metrics = not self.show_metrics
        self.redraw()

    def edit_ruler_size(self):
        new_px = simpledialog.askstring("Линейка", "Новая длина в пикселях (1 м = 100 см):",
                                        parent=self.root)
        if not new_px:
            return
        try:
            px = float(new_px.replace(',', '.'))
        except ValueError:
            return
        if px <= 0:
            return
        app_settings.settings["ruler_pixels"] = px
        app_settings.save_settings(app_settings.settings)
        self.ruler_data = (px, 100)
        self.ruler_px_per_meter = px
        if self.metric_ruler and self.ruler_center:
            cx, cy = self.ruler_center
            self._create_ruler(cx, cy)
        self.update_metric_labels()
        self.redraw()

    def update_ruler_scale(self):
        if not self.metric_ruler or self.ruler_center is None:
            return
        cx, cy = self.ruler_center
        length_px, _ = self.ruler_data
        half = (length_px / self.scale) / 2
        node1 = Device(cx - half, cy, "узел", 0)
        node2 = Device(cx + half, cy, "узел", 0)
        line = {'port1': node1.ports[0], 'port2': node2.ports[0], 'label': "100 см / 1 м"}
        self.metric_groups['ruler']['devices'] = [node1, node2]
        self.metric_groups['ruler']['lines'] = [line]
        self.metric_ruler = {'nodes': [node1, node2], 'line': line}

    def update_metric_lines_after_move(self, moved_node):
        for group_name, group in self.metric_groups.items():
            for line in group['lines']:
                if line['port1'].device is moved_node or line['port2'].device is moved_node:
                    if group_name == 'angle':
                        self.recalculate_angle_labels()
                        return
        self.update_metric_labels()

    def update_metric_labels(self):
        ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200) or 200
        self._update_ruler_label(ruler_px_per_meter)
        self._update_tape_labels(ruler_px_per_meter)
        self.recalculate_angle_labels()

    def _update_ruler_label(self, ruler_px_per_meter):
        devices = self.metric_groups['ruler']['devices']
        lines = self.metric_groups['ruler']['lines']
        if len(devices) == 2 and lines:
            fixed_px, _ = self.ruler_data
            fixed_cm = fixed_px * (100 / ruler_px_per_meter)
            lines[0]['label'] = f"{fixed_px:.0f} px / {fixed_cm:.1f} см"

    def _update_tape_labels(self, ruler_px_per_meter):
        total_px = 0
        for line in self.metric_groups['tape']['lines']:
            x1, y1 = line['port1'].get_abs_pos()
            x2, y2 = line['port2'].get_abs_pos()
            length_px = math.hypot(x2 - x1, y2 - y1) * self.scale
            line['label'] = f"{length_px / ruler_px_per_meter:.2f} м"
            total_px += length_px
        has_nodes = bool(self.metric_groups['tape']['devices'])
        self.tape_total_length = total_px / ruler_px_per_meter if has_nodes else 0

    def recalculate_angle_labels(self):
        devices = self.metric_groups['angle']['devices']
        lines = self.metric_groups['angle']['lines']
        if len(devices) != 3 or len(lines) != 2:
            return
        n1, n2, n3 = devices
        ax, ay = n1.x - n2.x, n1.y - n2.y
        bx, by = n3.x - n2.x, n3.y - n2.y
        angle = math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by))
        if angle < 0:
            angle += 360
        lines[1]['label'] = f"{angle:.2f}°"

    def update_total_tape_length(self):
        devices = self.metric_groups['tape']['devices']
        if len(devices) < 2:
            self.tape_total_length = 0
            return
        ruler_px = app_settings.settings.get("ruler_pixels", 200) or 200
        total_px = 0
        for a, b in zip(devices, devices[1:]):
            x1, y1 = a.ports[0].get_abs_pos()
            x2, y2 = b.ports[0].get_abs_pos()
            total_px += math.hypot(x2 - x1, y2 - y1) * self.scale
        self.tape_total_length = total_px / ruler_px

    # ==================== ПРОЕКТ ====================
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
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0
        self._sync_zoom_widgets(100)
        self.clear_metric_tool('all')
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        self.temp_dir = None

    def open_project(self):
        zip_path = filedialog.askopenfilename(
            title="Открыть проект", filetypes=[("ZIP файлы", "*.zip"), ("Все файлы", "*.*")])
        if not zip_path:
            return
        temp_dir = tempfile.mkdtemp()
        try:
            with zipfile.ZipFile(zip_path, 'r') as zf:
                zf.extractall(temp_dir)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось распаковать архив: {e}")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return

        if not self._load_project_background(temp_dir):
            self.bg_image_orig = None
            self.bg_tiles.clear()
            self.bg_tile_cache.clear()

        db_files = [f for f in os.listdir(temp_dir) if f.endswith('.sqlite')]
        if not db_files:
            messagebox.showerror("Ошибка", "В архиве нет файла базы данных")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return
        try:
            self.load_from_db(os.path.join(temp_dir, db_files[0]))
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка загрузки данных: {e}")
            shutil.rmtree(temp_dir, ignore_errors=True)
            return

        self._maybe_import_project_settings(temp_dir)
        self.current_project_path = zip_path
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        self.temp_dir = temp_dir
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.redraw()
        messagebox.showinfo("Успех", "Проект открыт")

    def _load_project_background(self, temp_dir):
        images = [f for f in os.listdir(temp_dir)
                  if f.startswith("background.")
                  and f.lower().endswith(('.png', '.jpg', '.jpeg', '.bmp', '.gif'))]
        if not images:
            return False
        try:
            self.load_background_image(os.path.join(temp_dir, images[0]))
            return True
        except Exception as e:
            messagebox.showwarning("Предупреждение", f"Не удалось загрузить изображение: {e}")
            return False

    def _maybe_import_project_settings(self, temp_dir):
        settings_file = os.path.join(temp_dir, "project_settings.json")
        if not os.path.exists(settings_file):
            return
        if not messagebox.askyesno("Импорт настроек", "Обнаружены настройки проекта. Импортировать их?"):
            return
        try:
            with open(settings_file, 'r', encoding='utf-8') as f:
                project_settings = json.load(f)
            app_settings.settings = project_settings
            app_settings.save_settings(project_settings)
            self.grid_enabled = app_settings.settings.get("grid_enabled", True)
            self.grid_size = app_settings.settings.get("grid_size", 20)
            self.ruler_px_per_meter = app_settings.settings.get("ruler_pixels", 200)
            messagebox.showinfo("Успех", "Настройки импортированы")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось импортировать настройки: {e}")

    def save_project(self):
        if self.current_project_path:
            self.save_to_zip(self.current_project_path)
        else:
            self.save_project_as()

    def save_project_as(self):
        zip_path = filedialog.asksaveasfilename(
            title="Сохранить проект как", defaultextension=".zip",
            filetypes=[("ZIP файлы", "*.zip")])
        if not zip_path:
            return
        self.save_to_zip(zip_path)
        self.current_project_path = zip_path

    def save_to_zip(self, zip_path):
        temp_dir = tempfile.mkdtemp()
        try:
            self._write_project_background(temp_dir)
            self.save_to_db(os.path.join(temp_dir, "project.sqlite"))
            self._write_project_settings(temp_dir)
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_STORED) as zf:
                for root_dir, _dirs, files in os.walk(temp_dir):
                    for file in files:
                        full = os.path.join(root_dir, file)
                        zf.write(full, os.path.relpath(full, temp_dir))
        except Exception as e:
            messagebox.showerror("Ошибка", f"Ошибка сохранения: {e}")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _write_project_background(self, temp_dir):
        bg_path = os.path.join(temp_dir, "background.png")
        if self.bg_image_orig:
            self.bg_image_orig.save(bg_path, "PNG")
        else:
            Image.new('RGB', (800, 600), color='white').save(bg_path, 'PNG')

    def _write_project_settings(self, temp_dir):
        path = os.path.join(temp_dir, "project_settings.json")
        saver = getattr(app_settings, "save_settings_to_file", None)
        if callable(saver):
            saver(path, app_settings.settings)
        else:
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(app_settings.settings, f, ensure_ascii=False, indent=2)

    # ---------- БД ----------
    def save_to_db(self, db_path):
        conn = sqlite3.connect(db_path)
        try:
            c = conn.cursor()
            self._create_db_schema(c)
            port_to_id = self._insert_devices(c)
            self._insert_lines(c, port_to_id)
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _create_db_schema(cursor):
        cursor.execute('''CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            x REAL, y REAL, type TEXT, num_ports INTEGER,
            angle INTEGER, custom_name TEXT, width REAL, height REAL, is_node INTEGER,
            user_width REAL, user_height REAL, user_rows INTEGER, user_gap REAL, user_port_radius REAL
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS ports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id INTEGER, x REAL, y REAL, name TEXT,
            FOREIGN KEY(device_id) REFERENCES devices(id)
        )''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS lines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            port1_id INTEGER, port2_id INTEGER,
            color TEXT, dash TEXT, label TEXT,
            FOREIGN KEY(port1_id) REFERENCES ports(id),
            FOREIGN KEY(port2_id) REFERENCES ports(id)
        )''')

    def _insert_devices(self, cursor):
        port_to_id = {}
        for dev in self.devices:
            cursor.execute("""INSERT INTO devices
                (x, y, type, num_ports, angle, custom_name, width, height, is_node,
                 user_width, user_height, user_rows, user_gap, user_port_radius)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                           (dev.x, dev.y, dev.type, dev.num_ports, dev.angle, dev.custom_name,
                            dev.width, dev.height, 1 if dev.is_node else 0,
                            dev.user_width, dev.user_height, dev.user_rows,
                            dev.user_gap, dev.user_port_radius))
            dev_id = cursor.lastrowid
            for port in dev.ports:
                cursor.execute("INSERT INTO ports (device_id, x, y, name) VALUES (?,?,?,?)",
                               (dev_id, port.x, port.y, port.name))
                port_to_id[port] = cursor.lastrowid
        return port_to_id

    def _insert_lines(self, cursor, port_to_id):
        for line in self.lines:
            p1, p2 = line['port1'], line['port2']
            if p1 in port_to_id and p2 in port_to_id:
                cursor.execute("INSERT INTO lines (port1_id, port2_id, color, dash, label) "
                               "VALUES (?,?,?,?,?)",
                               (port_to_id[p1], port_to_id[p2], line.get('color', 'blue'),
                                str(line.get('dash', None)), line.get('label', '')))

    def load_from_db(self, db_path):
        self.devices.clear()
        self.lines.clear()
        self.highlighted_port = None
        conn = sqlite3.connect(db_path)
        try:
            c = conn.cursor()
            devices_data = self._read_devices(c)
            self._build_devices_from_rows(devices_data)
            port_map = self._map_ports(c)
            self._build_lines_from_rows(c, port_map)
        finally:
            conn.close()
        self.redraw()

    @staticmethod
    def _read_devices(cursor):
        cursor.execute("PRAGMA table_info(devices)")
        columns = [col[1] for col in cursor.fetchall()]
        if 'user_width' not in columns:
            rows = cursor.execute(
                "SELECT id, x, y, type, num_ports, angle, custom_name, width, height, is_node "
                "FROM devices").fetchall()
            return [row + (None, None, None, None, None) for row in rows]
        return cursor.execute(
            """SELECT id, x, y, type, num_ports, angle, custom_name, width, height, is_node,
                      user_width, user_height, user_rows, user_gap, user_port_radius
               FROM devices""").fetchall()

    def _build_devices_from_rows(self, rows):
        for row in rows:
            (dev_id, x, y, typ, num_ports, angle, custom_name, width, height, is_node,
             user_width, user_height, user_rows, user_gap, user_port_radius) = row
            dev = Device(x, y, typ, num_ports)
            dev.angle = angle
            dev.custom_name = custom_name or ''
            dev.is_node = bool(is_node)
            dev.width = width if width is not None else 80
            dev.height = height if height is not None else 40
            dev.user_width = user_width if user_width is not None else dev.width
            dev.user_height = user_height if user_height is not None else dev.height
            dev.user_rows = user_rows
            dev.user_gap = user_gap
            dev.user_port_radius = user_port_radius
            if dev.is_node:
                dev.width = dev.height = 0
                dev.user_width = dev.user_height = 0
            dev.update_ports()
            dev.db_id = dev_id
            self.devices.append(dev)

    def _map_ports(self, cursor):
        by_dev = {getattr(d, 'db_id', None): d for d in self.devices}
        port_map = {}
        for port_id, dev_id, x, y, name in cursor.execute(
                "SELECT id, device_id, x, y, name FROM ports").fetchall():
            dev = by_dev.get(dev_id)
            if not dev:
                continue
            for p in dev.ports:
                if abs(p.x - x) < 0.001 and abs(p.y - y) < 0.001 and p.name == name:
                    port_map[port_id] = p
                    p.db_id = port_id
                    break
        return port_map

    def _build_lines_from_rows(self, cursor, port_map):
        rows = cursor.execute("SELECT id, port1_id, port2_id, color, dash, label FROM lines").fetchall()
        for _line_id, p1_id, p2_id, color, dash_str, label in rows:
            if p1_id not in port_map or p2_id not in port_map:
                continue
            self.lines.append({'port1': port_map[p1_id], 'port2': port_map[p2_id],
                               'color': color, 'dash': self._parse_dash(dash_str),
                               'label': label or ''})

    @staticmethod
    def _parse_dash(dash_str):
        if not dash_str or dash_str == 'None':
            return None
        try:
            value = ast.literal_eval(dash_str)
            return value if isinstance(value, (tuple, list)) else None
        except (ValueError, SyntaxError):
            return None

    # ---------- фон / экспорт ----------
    def export_image(self):
        file_path = filedialog.asksaveasfilename(
            title="Сохранить изображение", defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg"), ("BMP", "*.bmp")])
        if not file_path:
            return
        self.redraw()
        self.canvas.update_idletasks()
        x, y = self.canvas.winfo_rootx(), self.canvas.winfo_rooty()
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        ImageGrab.grab((x, y, x + w, y + h)).save(file_path)
        messagebox.showinfo("Успех", "Изображение сохранено")

    def load_background_image_dialog(self):
        file_path = filedialog.askopenfilename(
            title="Выберите изображение для фона",
            filetypes=[("Изображения", "*.png *.jpg *.jpeg *.bmp *.gif")])
        if file_path:
            self.load_background_image(file_path)

    def load_background_image(self, img_path):
        try:
            self.bg_image_orig = Image.open(img_path)
            self.bg_image_width, self.bg_image_height = self.bg_image_orig.size
            self.bg_tiles.clear()
            self.bg_tile_cache.clear()
            self._slice_background()
            self.redraw()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось загрузить изображение: {e}")

    def _slice_background(self):
        size = self.bg_tile_size
        cols = (self.bg_image_width + size - 1) // size
        rows = (self.bg_image_height + size - 1) // size
        for row in range(rows):
            for col in range(cols):
                x0, y0 = col * size, row * size
                x1 = min(x0 + size, self.bg_image_width)
                y1 = min(y0 + size, self.bg_image_height)
                if x1 < self.bg_image_width:
                    x1 += 1
                if y1 < self.bg_image_height:
                    y1 += 1
                tile = self.bg_image_orig.crop((x0, y0, x1, y1))
                self.bg_tiles.append((col, row, tile, x0, y0, x1, y1))

    # ==================== ОКНО НАСТРОЕК ====================
    def open_settings_window(self):
        win = tk.Toplevel(self.root)
        win.title("Настройки")
        win.geometry("520x620")
        win.transient(self.root)
        win.grab_set()
        win.focus_force()

        current = copy.deepcopy(app_settings.settings)
        current.setdefault("device_defaults", {})

        tabs, buttons = self._build_settings_tabs(win)
        general_vars, grid_var, units_var = self._fill_general_tab(tabs['general'][1], current)
        device_vars = self._fill_devices_tab(tabs['devices'][1], current)
        metric_vars = self._fill_metrics_tab(tabs['metrics'][1], current)

        self._show_settings_tab(tabs, buttons, 'general')
        for name in tabs:
            buttons[name].config(command=lambda n=name: self._show_settings_tab(tabs, buttons, n))

        btn_frame = tk.Frame(win)
        btn_frame.pack(pady=10)
        tk.Button(btn_frame, text="Сохранить",
                  command=lambda: self._save_settings(
                      win, current, general_vars, grid_var, units_var, device_vars, metric_vars)
                  ).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Отмена", command=win.destroy).pack(side=tk.LEFT, padx=5)

    def _build_settings_tabs(self, win):
        tab_frame = tk.Frame(win)
        tab_frame.pack(fill=tk.X, padx=5, pady=5)
        content = tk.Frame(win)
        content.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        specs = (('general', "Общие настройки"),
                 ('devices', "Настройки устройств"),
                 ('metrics', "Настройки метрик"))
        tabs, buttons = {}, {}
        for name, title in specs:
            btn = tk.Button(tab_frame, text=title, width=20)
            btn.pack(side=tk.LEFT, padx=2)
            buttons[name] = btn
            tabs[name] = self._create_scrollable_frame(content)
        return tabs, buttons

    def _create_scrollable_frame(self, parent):
        frame = tk.Frame(parent)
        canvas = tk.Canvas(frame, highlightthickness=0)
        sb = tk.Scrollbar(frame, orient=tk.VERTICAL, command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        inner = tk.Frame(canvas)
        win_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfig(win_id, width=e.width))
        canvas.bind("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))
        return frame, inner
        
    def _move_view(self, dx, dy):
        """Переместить вид на холсте на dx, dy пикселей"""
        self.offset_x += dx
        self.offset_y += dy
        self.request_redraw()

    def _zoom_by_percent(self, percent_delta):
        """Изменить масштаб на percent_delta процентов (например, +25 или -25)"""
        current_percent = int(self.scale * 100)
        new_percent = current_percent + percent_delta
        new_percent = max(10, min(2000, new_percent))
        self.apply_zoom_centered(new_percent)

    def _show_settings_tab(self, tabs, buttons, active):
        for name, (frame, _inner) in tabs.items():
            if name == active:
                frame.pack(fill=tk.BOTH, expand=True)
                buttons[name].config(relief=tk.SUNKEN)
            else:
                frame.pack_forget()
                buttons[name].config(relief=tk.RAISED)

    def _add_field_rows(self, parent, fields, current):
        variables = {}
        for key, label, caster, default in fields:
            row = tk.Frame(parent)
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text=label).pack(side=tk.LEFT)
            var = tk.StringVar(value=str(current.get(key, default)))
            tk.Entry(row, textvariable=var, width=10).pack(side=tk.RIGHT)
            variables[key] = (var, caster, default)
        return variables

    def _fill_general_tab(self, parent, current):
        variables = self._add_field_rows(parent, GENERAL_FIELDS, current)
        grid_var = tk.BooleanVar(value=current.get("grid_enabled", True))
        tk.Checkbutton(parent, text="Включить сетку", variable=grid_var).pack(anchor=tk.W, pady=2)
        
        units_frame = tk.Frame(parent)
        units_frame.pack(fill=tk.X, pady=5)
        tk.Label(units_frame, text="Единицы измерения для размеров устройств:").pack(anchor=tk.W)
        units_var = tk.StringVar(value=current.get("units", "px"))
        tk.Radiobutton(units_frame, text="Пиксели", variable=units_var, value="px").pack(anchor=tk.W)
        tk.Radiobutton(units_frame, text="Сантиметры", variable=units_var, value="cm").pack(anchor=tk.W)
        
        # ===== LOD: пороги детализации =====
        lod_frame = tk.LabelFrame(parent, text="Качество отрисовки устройств (LOD, % масштаба)",
                                  padx=5, pady=5)
        lod_frame.pack(fill=tk.X, pady=5)
        tk.Label(lod_frame, text="Уровни детализации переключаются при зуме:",
                 font=("Arial", 8, "italic")).pack(anchor=tk.W)
        
        lod_fields = [
            ("lod_full_threshold", "Полная прогрузка (выше %):", int, 400),
            ("lod_blurry_threshold", "Мыльная прогрузка (выше %):", int, 150),
            ("lod_medium_threshold", "Неполная+мыльная (выше %):", int, 50),
            ("lod_low_threshold", "Минимальная (выше %):", int, 20),
        ]
        lod_vars = self._add_field_rows(lod_frame, lod_fields, current)
        variables.update(lod_vars)
        
        return variables, grid_var, units_var

    def _fill_devices_tab(self, parent, current):
        device_vars = {}
        types = [t for t, _ in DEVICE_TYPES]
        for dtype in types:
            defaults = current["device_defaults"].setdefault(dtype, {})
            box = tk.Frame(parent, relief=tk.GROOVE, bd=2)
            box.pack(fill=tk.X, pady=3)
            tk.Label(box, text=dtype, font=("Arial", 10, "bold")).pack(anchor=tk.W)
            fields = {}
            if dtype != "узел":
                fields["width"] = self._add_labeled_entry(box, "Ширина:", defaults.get("width", 80), int)
                fields["height"] = self._add_labeled_entry(box, "Высота:", defaults.get("height", 40), int)
            fields["fill"] = self._add_labeled_entry(
                box, "Цвет заливки:", defaults.get("fill", "white" if dtype == "узел" else "lightgray"), str)
            fields["outline"] = self._add_labeled_entry(box, "Цвет контура:", defaults.get("outline", "black"), str)
            device_vars[dtype] = fields
        return device_vars

    def _add_labeled_entry(self, parent, label, value, caster):
        row = tk.Frame(parent)
        row.pack(fill=tk.X)
        tk.Label(row, text=label).pack(side=tk.LEFT)
        var = tk.StringVar(value=str(value))
        tk.Entry(row, textvariable=var, width=12).pack(side=tk.LEFT, padx=5)
        return var, caster, value

    def _fill_metrics_tab(self, parent, current):
        return self._add_field_rows(parent, METRIC_FIELDS, current)

    def _save_settings(self, win, current, general_vars, grid_var, units_var, device_vars, metric_vars):
        try:
            self._apply_field_vars(current, general_vars)
            self._apply_field_vars(current, metric_vars)
            current["grid_enabled"] = grid_var.get()
            current["units"] = units_var.get()
            for dtype, fields in device_vars.items():
                target = current["device_defaults"].setdefault(dtype, {})
                self._apply_field_vars(target, fields)
            self._validate_settings(current)
        except ValueError as e:
            messagebox.showerror("Ошибка", f"Неверное значение: {e}")
            return

        app_settings.settings = current
        app_settings.save_settings(current)
        self.grid_enabled = current["grid_enabled"]
        self.grid_size = current["grid_size"]
        self.ruler_px_per_meter = current["ruler_pixels"]
        self.ruler_data = (current["ruler_pixels"], 100)
        self.update_metric_labels()
        self.redraw()
        win.destroy()
        messagebox.showinfo("Успех", "Настройки сохранены и применены")

    @staticmethod
    def _apply_field_vars(target, variables):
        for key, (var, caster, default) in variables.items():
            raw = var.get().strip().replace(',', '.')
            target[key] = caster(raw) if raw else default

    @staticmethod
    def _validate_settings(current):
        if current["grid_size"] < 2:
            raise ValueError("размер ячейки должен быть >= 2")
        if current["ruler_pixels"] <= 0:
            raise ValueError("длина линейки должна быть > 0")
        if current["port_radius"] < 0 or current["node_radius"] < 0:
            raise ValueError("радиус не может быть отрицательным")
        # Валидация LOD-порогов
        t_full = current.get("lod_full_threshold", 400)
        t_blurry = current.get("lod_blurry_threshold", 150)
        t_medium = current.get("lod_medium_threshold", 50)
        t_low = current.get("lod_low_threshold", 20)
        if not (t_full > t_blurry > t_medium > t_low > 0):
            raise ValueError("пороги LOD должны быть в порядке: полный > мыльный > средний > минимальный > 0")

    # ==================== ЗАВЕРШЕНИЕ ====================
    def on_closing(self):
        if self.after_id:
            self.root.after_cancel(self.after_id)
            self.after_id = None
        if self._redraw_job is not None:
            try:
                self.canvas.after_cancel(self._redraw_job)
            except Exception:
                pass
            self._redraw_job = None
        if self.current_project_path and (self.devices or self.lines):
            if messagebox.askyesno("Сохранить изменения", "Сохранить изменения перед выходом?"):
                self.save_project()
        if self.temp_dir and os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)
        self.root.destroy()