# settings.py
import json
import os

DEFAULT_SETTINGS = {
    "device_defaults": {
        "коммутатор": {"width": 80, "height": 40, "fill": "lightgray", "outline": "black"},
        "кросс": {"width": 80, "height": 40, "fill": "lightgray", "outline": "black"},
        "роутер": {"width": 80, "height": 40, "fill": "lightgray", "outline": "black"},
        "сервер": {"width": 80, "height": 40, "fill": "lightgray", "outline": "black"},
        "камера": {"width": 60, "height": 60, "fill": "lightblue", "outline": "black"},
        "компьютер": {"width": 80, "height": 40, "fill": "lightgray", "outline": "black"},
        "муфта": {"width": 80, "height": 40, "fill": "lightgray", "outline": "black"},
        "принтер": {"width": 80, "height": 40, "fill": "orange", "outline": "black"},
        "переход_вверх": {"width": 60, "height": 30, "fill": "lightgray", "outline": "black"},
        "переход_вниз": {"width": 60, "height": 30, "fill": "lightgray", "outline": "black"},
        "транзит": {"width": 80, "height": 30, "fill": "lightgray", "outline": "black"},
        "узел": {"radius": 4, "fill": "white", "outline": "black"}
    },
    "port_radius": 5,
    "node_radius": 4,
    "line_label_size": 8,
    "device_label_size": 10,
    "port_label_size": 8,
    "line_width": 2,
    "port_gap": 6,
    "grid_enabled": True,
    "grid_size": 20,
    "tube_threshold": 3.0,
    "lod_quality": 3  # 1=максимальное качество, 5=минимальное
}

SETTINGS_FILE = "bin/settings.json"

def ensure_bin_folder():
    if not os.path.exists("bin"):
        os.makedirs("bin")

def load_settings():
    ensure_bin_folder()
    if os.path.exists(SETTINGS_FILE):
        try:
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                user_settings = json.load(f)
            # Объединяем с дефолтными, чтобы новые поля не потерялись
            merged = DEFAULT_SETTINGS.copy()
            for key, value in user_settings.items():
                if key in merged:
                    if isinstance(value, dict) and isinstance(merged[key], dict):
                        merged[key].update(value)
                    else:
                        merged[key] = value
                else:
                    merged[key] = value
            return merged
        except Exception:
            return DEFAULT_SETTINGS.copy()
    else:
        save_settings(DEFAULT_SETTINGS)
        return DEFAULT_SETTINGS.copy()

def save_settings(settings):
    ensure_bin_folder()
    with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)

def save_settings_to_file(filepath, settings):
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)

# Глобальный объект настроек (загружается при старте)
settings = load_settings()