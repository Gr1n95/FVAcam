import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk
import threading
from PIL import Image
import cv2
import os
from pathlib import Path
from database import (
    get_devices, add_device, update_device, delete_device,
    get_setting, set_setting,
    get_detections_filtered, get_detections_count
)
from camera_manager import CameraThread, find_stream_url
from detection import get_model_classes

# Настройка темы
ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


class AnimatedButton(ctk.CTkButton):
    """Кнопка с анимацией при наведении"""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.original_color = self._fg_color
        self.hover_color = self._hover_color
        self.bind("<Enter>", self.on_enter)
        self.bind("<Leave>", self.on_leave)

    def on_enter(self, event):
        self.configure(fg_color=self.hover_color)

    def on_leave(self, event):
        self.configure(fg_color=self.original_color)


class ModernCameraApp:
    def __init__(self, root):
        self.root = root
        self.root.title(" FVA CAM ")
        self.root.geometry("1400x900")
        self.root.minsize(1200, 700)
        self.root.configure(bg='#f0f0f0')

        # Переменные камер
        self.camera_threads = {}
        self.camera_frames = {}
        self.camera_images = {}
        self.enlarged_windows = {}
        self.enlarged_callbacks = {}
        self.selected_device_id = None

        # Вкладки
        self.devices_view = None
        self.live_view = None
        self.logs_view = None
        self.settings_view = None
        self.nav_buttons = {}

        # Построение интерфейса
        self.create_sidebar()
        self.create_main_content()

        # Начальная загрузка данных
        self.refresh_devices_list()
        self.refresh_camera_grid()

        self.current_page = 0
        self.items_per_page = 50

        # Корректное завершение
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)

    # ---------- НАВИГАЦИЯ ----------
    def show_devices_view(self):
        if self.devices_view:
            self.hide_all_views()
            self.devices_view.pack(fill="both", expand=True)
            self.header_title.configure(text="Управление камерами")
            self.update_nav_selection("📷 Камеры")

    def show_live_view(self):
        if self.live_view:
            self.hide_all_views()
            self.live_view.pack(fill="both", expand=True)
            self.header_title.configure(text="Мониторинг камер")
            self.update_nav_selection("🖼️ Мониторинг")
            self.refresh_camera_grid()

    def show_logs_view(self):
        if self.logs_view:
            self.hide_all_views()
            self.logs_view.pack(fill="both", expand=True)
            self.header_title.configure(text="📊 Журнал событий")
            self.update_nav_selection("📊 События")
            self.refresh_logs()

    def show_settings_view(self):
        if self.settings_view:
            self.hide_all_views()
            self.settings_view.pack(fill="both", expand=True)
            self.header_title.configure(text="⚙️ Настройки системы")
            self.update_nav_selection("⚙️ Настройки")

    def hide_all_views(self):
        for view in [self.devices_view, self.live_view, self.logs_view, self.settings_view]:
            if view:
                view.pack_forget()

    def update_nav_selection(self, selected_text):
        for text, btn in self.nav_buttons.items():
            if text == selected_text:
                btn.configure(fg_color="#3b82f6", text_color="white")
            else:
                btn.configure(fg_color="transparent", text_color="#cbd5e0")

    # ---------- ПОСТРОЕНИЕ ИНТЕРФЕЙСА ----------
    def create_sidebar(self):
        self.sidebar = ctk.CTkFrame(self.root, width=280, corner_radius=0, fg_color="#2d3748")
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)

        # Логотип
        logo_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        logo_frame.pack(fill="x", pady=(30, 20))
        ctk.CTkLabel(logo_frame, text="RPiCam", font=ctk.CTkFont(size=24, weight="bold"),
                     text_color="white").pack(pady=10)
        ctk.CTkLabel(logo_frame, text="ComputerVision", font=ctk.CTkFont(size=12),
                     text_color="#a0aec0").pack()

        ctk.CTkFrame(self.sidebar, height=2, fg_color="#4a5568").pack(fill="x", padx=20, pady=10)

        # Кнопки навигации
        nav_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        nav_frame.pack(fill="x", padx=15, pady=10)

        nav_items = [
            ("📷 Камеры", self.show_devices_view, "primary"),
            ("🖼️ Мониторинг", self.show_live_view, "secondary"),
            ("📊 События", self.show_logs_view, "secondary"),
            ("⚙️ Настройки", self.show_settings_view, "secondary")
        ]

        for text, command, color in nav_items:
            btn = AnimatedButton(
                nav_frame, text=text, command=command, height=45, corner_radius=10,
                font=ctk.CTkFont(size=14), anchor="w",
                fg_color="#3b82f6" if color == "primary" else "transparent",
                hover_color="#2563eb" if color == "primary" else "#4a5568",
                text_color="white" if color == "primary" else "#cbd5e0"
            )
            btn.pack(fill="x", pady=3)
            self.nav_buttons[text] = btn

        # Статистика
        stats_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        stats_frame.pack(side="bottom", fill="x", padx=15, pady=20)
        ctk.CTkFrame(stats_frame, height=1, fg_color="#4a5568").pack(fill="x", pady=10)
        self.stats_label = ctk.CTkLabel(stats_frame, text="📊 Статистика\nАктивных: 0\nВсего: 0",
                                        font=ctk.CTkFont(size=12), text_color="#cbd5e0", justify="left")
        self.stats_label.pack(anchor="w", pady=5)

    def create_main_content(self):
        self.main_content = ctk.CTkFrame(self.root, fg_color="#f7fafc", corner_radius=0)
        self.main_content.pack(side="right", fill="both", expand=True)

        self.inner_content = ctk.CTkFrame(self.main_content, fg_color="transparent")
        self.inner_content.pack(fill="both", expand=True, padx=20, pady=20)

        self.header_frame = ctk.CTkFrame(self.inner_content, fg_color="transparent", height=60)
        self.header_frame.pack(fill="x", pady=(0, 20))
        self.header_frame.pack_propagate(False)

        self.header_title = ctk.CTkLabel(self.header_frame, text="Управление камерами",
                                         font=ctk.CTkFont(size=28, weight="bold"), text_color="#1a202c")
        self.header_title.pack(side="left")

        self.content_container = ctk.CTkFrame(self.inner_content, fg_color="transparent")
        self.content_container.pack(fill="both", expand=True)

        self.create_devices_view()
        self.create_live_view()
        self.create_logs_view()
        self.create_settings_view()

        self.show_devices_view()

    # ---------- ВКЛАДКА "КАМЕРЫ" ----------
    def create_devices_view(self):
        self.devices_view = ctk.CTkFrame(self.content_container, fg_color="transparent")

        action_bar = ctk.CTkFrame(self.devices_view, fg_color="transparent")
        action_bar.pack(fill="x", pady=(0, 15))

        AnimatedButton(action_bar, text="➕ Добавить камеру", command=self.add_device_dialog,
                       height=40, corner_radius=8, font=ctk.CTkFont(size=13, weight="bold"),
                       fg_color="#10b981", hover_color="#059669").pack(side="left", padx=(0, 10))
        AnimatedButton(action_bar, text="🔄 Обновить список", command=self.refresh_devices_list,
                       height=40, corner_radius=8, font=ctk.CTkFont(size=13),
                       fg_color="#3b82f6", hover_color="#2563eb").pack(side="left")

        devices_container = ctk.CTkFrame(self.devices_view, corner_radius=10, fg_color="white",
                                         border_width=1, border_color="#e2e8f0")
        devices_container.pack(fill="both", expand=True)

        headers_frame = ctk.CTkFrame(devices_container, fg_color="#f8fafc", height=45,
                                     border_width=1, border_color="#e2e8f0")
        headers_frame.pack(fill="x")
        headers_frame.pack_propagate(False)

        for text, width in [("ID", 60), ("Название", 200), ("Тип", 100), ("URL", 350), ("Статус", 100)]:
            ctk.CTkLabel(headers_frame, text=text, font=ctk.CTkFont(size=12, weight="bold"),
                         text_color="#64748b", width=width).pack(side="left", padx=5)

        self.devices_scroll = ctk.CTkScrollableFrame(devices_container, fg_color="white", height=400)
        self.devices_scroll.pack(fill="both", expand=True, padx=1, pady=1)

        self.devices_cards_frame = ctk.CTkFrame(self.devices_scroll, fg_color="transparent")
        self.devices_cards_frame.pack(fill="both", expand=True)

        self.create_context_menu()

    def create_context_menu(self):
        self.context_menu = tk.Menu(self.root, tearoff=0, bg='white', fg='#1a202c',
                                    activebackground='#3b82f6', activeforeground='white',
                                    font=('Segoe UI', 11), bd=1, relief='solid')
        self.context_menu.add_command(label="✏️  Редактировать", command=self.edit_selected_device)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🔘  Включить/Выключить", command=self.toggle_selected_device)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🗑️  Удалить", command=self.delete_selected_device)

    def refresh_devices_list(self):
        for widget in self.devices_cards_frame.winfo_children():
            widget.destroy()

        devices = get_devices()
        for dev in devices:
            row = ctk.CTkFrame(self.devices_cards_frame, fg_color="white", height=50,
                               border_width=1, border_color="#e2e8f0")
            row.pack(fill="x")
            row.pack_propagate(False)
            row.device_id = dev["id"]

            ctk.CTkLabel(row, text=str(dev["id"]), width=60, text_color="#1a202c").pack(side="left", padx=5)
            ctk.CTkLabel(row, text=dev["name"], width=200, anchor="w", text_color="#1a202c").pack(side="left", padx=5)
            ctk.CTkLabel(row, text=dev["type"], width=100, text_color="#1a202c").pack(side="left", padx=5)

            url_text = dev["url"] or "Локальная камера"
            if len(url_text) > 40:
                url_text = url_text[:37] + "..."
            ctk.CTkLabel(row, text=url_text, width=350, anchor="w", text_color="#4a5568").pack(side="left", padx=5)

            status_color = "#10b981" if dev["is_active"] else "#ef4444"
            status_text = "Активна" if dev["is_active"] else "Неактивна"
            ctk.CTkLabel(row, text=status_text, text_color=status_color, width=100).pack(side="left", padx=5)

            for w in row.winfo_children():
                w.bind("<Button-1>", lambda e, d=dev["id"]: self.select_device(d))
                w.bind("<Double-Button-1>", lambda e, d=dev["id"]: self.edit_device_by_id(d))
                w.bind("<Button-3>", lambda e, d=dev["id"]: self.show_context_menu(e, d))
                w.bind("<Enter>", lambda e, r=row, d=dev["id"]: self.on_row_hover(r, d, True))
                w.bind("<Leave>", lambda e, r=row, d=dev["id"]: self.on_row_hover(r, d, False))

        active_count = sum(1 for d in devices if d["is_active"])
        self.stats_label.configure(text=f"📊 Статистика\nАктивных: {active_count}\nВсего: {len(devices)}")

    def on_row_hover(self, row, device_id, hover):
        try:
            if hover and device_id != self.selected_device_id:
                row.configure(fg_color="#f1f5f9")
            elif not hover and device_id != self.selected_device_id:
                row.configure(fg_color="white")
        except Exception:
            pass

    def select_device(self, device_id):
        if self.selected_device_id:
            for w in self.devices_cards_frame.winfo_children():
                if getattr(w, 'device_id', None) == self.selected_device_id:
                    w.configure(fg_color="white")
        self.selected_device_id = device_id
        for w in self.devices_cards_frame.winfo_children():
            if getattr(w, 'device_id', None) == device_id:
                w.configure(fg_color="#dbeafe")

    def edit_device_by_id(self, device_id):
        self.select_device(device_id)
        self.edit_selected_device()

    def show_context_menu(self, event, device_id):
        self.select_device(device_id)
        dev = next((d for d in get_devices() if d["id"] == device_id), None)
        if dev:
            try:
                self.context_menu.entryconfigure(2, label="🔘  Выключить" if dev["is_active"] else "🔘  Включить")
            except Exception:
                pass
        try:
            self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.context_menu.grab_release()

    def edit_selected_device(self):
        if not self.selected_device_id:
            messagebox.showwarning("Внимание", "Выберите устройство")
            return
        dev = next((d for d in get_devices() if d["id"] == self.selected_device_id), None)
        if not dev:
            return

        dialog = ctk.CTkToplevel(self.root)
        dialog.title("Редактирование устройства")
        dialog.geometry("480x450")
        dialog.transient(self.root)
        dialog.configure(fg_color="#ffffff")
        self._center_window(dialog)

        content = ctk.CTkFrame(dialog, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=20, pady=20)

        ctk.CTkLabel(content, text="✏️ Редактирование камеры", font=ctk.CTkFont(size=18, weight="bold"),
                     text_color="#1a202c").pack(pady=(0, 20))

        ctk.CTkLabel(content, text="Название камеры", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        name_entry = ctk.CTkEntry(content, height=40)
        name_entry.insert(0, dev["name"])
        name_entry.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(content, text="URL потока", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        url_entry = ctk.CTkEntry(content, height=40)
        url_entry.insert(0, dev["url"] or "")
        url_entry.pack(fill="x", pady=(0, 15))

        cred_frame = ctk.CTkFrame(content, fg_color="transparent")
        cred_frame.pack(fill="x", pady=(0, 15))

        login_frame = ctk.CTkFrame(cred_frame, fg_color="transparent")
        login_frame.pack(side="left", fill="x", expand=True, padx=(0, 10))
        ctk.CTkLabel(login_frame, text="Логин", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        login_entry = ctk.CTkEntry(login_frame, height=40, placeholder_text="опционально")
        login_entry.insert(0, dev["username"] or "")
        login_entry.pack(fill="x")

        pass_frame = ctk.CTkFrame(cred_frame, fg_color="transparent")
        pass_frame.pack(side="right", fill="x", expand=True)
        ctk.CTkLabel(pass_frame, text="Пароль", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        pass_entry = ctk.CTkEntry(pass_frame, height=40, show="•", placeholder_text="опционально")
        pass_entry.insert(0, dev["password"] or "")
        pass_entry.pack(fill="x")

        status_frame = ctk.CTkFrame(content, fg_color="transparent")
        status_frame.pack(fill="x", pady=(10, 20))
        ctk.CTkLabel(status_frame, text="Статус:", text_color="#4a5568").pack(side="left", padx=(0, 10))
        status_var = ctk.BooleanVar(value=dev["is_active"])
        switch = ctk.CTkSwitch(status_frame, text="Активна" if dev["is_active"] else "Неактивна",
                               variable=status_var, command=lambda: switch.configure(
                                   text="Активна" if status_var.get() else "Неактивна"))
        switch.pack(side="left")

        def on_save():
            name = name_entry.get().strip()
            if not name:
                messagebox.showerror("Ошибка", "Введите название")
                return
            update_device(self.selected_device_id, name=name, url=url_entry.get().strip(),
                          username=login_entry.get().strip() or None,
                          password=pass_entry.get().strip() or None,
                          is_active=status_var.get())
            self.refresh_devices_list()
            self.refresh_camera_grid()
            dialog.destroy()

        btn_frame = ctk.CTkFrame(content, fg_color="transparent")
        btn_frame.pack()
        AnimatedButton(btn_frame, text="💾 Сохранить", command=on_save, width=120, height=40,
                       fg_color="#10b981", hover_color="#059669").pack(side="left", padx=(0, 10))
        AnimatedButton(btn_frame, text="❌ Отмена", command=dialog.destroy, width=120, height=40,
                       fg_color="#ef4444", hover_color="#dc2626").pack(side="left")

        dialog.focus_force()
        dialog.lift()

    def toggle_selected_device(self):
        if not self.selected_device_id:
            messagebox.showwarning("Внимание", "Выберите устройство")
            return
        dev = next((d for d in get_devices() if d["id"] == self.selected_device_id), None)
        if dev:
            new_status = not dev["is_active"]
            update_device(self.selected_device_id, is_active=new_status)
            self.refresh_devices_list()
            self.refresh_camera_grid()
            messagebox.showinfo("✅ Статус изменен",
                                f"Камера {dev['name']} {'включена' if new_status else 'выключена'}")

    def delete_selected_device(self):
        if not self.selected_device_id:
            messagebox.showwarning("Внимание", "Выберите устройство")
            return
        dev = next((d for d in get_devices() if d["id"] == self.selected_device_id), None)
        if not dev:
            return
        if not messagebox.askyesno("🗑️ Подтверждение", f"Удалить камеру '{dev['name']}'?"):
            return
        if self.selected_device_id in self.camera_threads:
            self.camera_threads[self.selected_device_id].stop()
            self.camera_threads[self.selected_device_id].join(timeout=1)
            del self.camera_threads[self.selected_device_id]
        delete_device(self.selected_device_id)
        self.refresh_devices_list()
        self.refresh_camera_grid()
        self.selected_device_id = None
        messagebox.showinfo("✅ Удалено", "Камера успешно удалена")

    # ---------- ВКЛАДКА "МОНИТОРИНГ" ----------
    def create_live_view(self):
        self.live_view = ctk.CTkFrame(self.content_container, fg_color="transparent")

        info_frame = ctk.CTkFrame(self.live_view, fg_color="transparent")
        info_frame.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(info_frame, text="🎥 Прямая трансляция со всех активных камер",
                     font=ctk.CTkFont(size=14), text_color="#64748b").pack(side="left")
        ctk.CTkLabel(info_frame, text="💡 Двойной клик для увеличения",
                     font=ctk.CTkFont(size=12), text_color="#3b82f6").pack(side="right")

        self.live_container = ctk.CTkScrollableFrame(self.live_view, fg_color="transparent")
        self.live_container.pack(fill="both", expand=True)
        self.grid_container = ctk.CTkFrame(self.live_container, fg_color="transparent")
        self.grid_container.pack(fill="both", expand=True)

    def refresh_camera_grid(self):
        # Остановка старых потоков
        for dev_id, thread in list(self.camera_threads.items()):
            thread.stop()
            thread.join(timeout=1)
        self.camera_threads.clear()
        self.camera_frames.clear()
        self.camera_images.clear()

        for widget in self.grid_container.winfo_children():
            widget.destroy()

        active_devices = [d for d in get_devices() if d["is_active"]]
        if not active_devices:
            ctk.CTkLabel(self.grid_container, text="📷 Нет активных камер\n\nДобавьте и включите камеры во вкладке 'Камеры'",
                         font=ctk.CTkFont(size=16), text_color="#94a3b8").pack(expand=True)
            return

        cols = min(3, len(active_devices))
        for idx, dev in enumerate(active_devices):
            row, col = divmod(idx, cols)

            card = ctk.CTkFrame(self.grid_container, corner_radius=10, fg_color="white",
                                border_width=1, border_color="#e2e8f0")
            card.grid(row=row, column=col, padx=10, pady=10, sticky="nsew")

            header = ctk.CTkFrame(card, fg_color="#f8fafc", height=40)
            header.pack(fill="x", padx=1, pady=(1, 0))
            header.pack_propagate(False)
            ctk.CTkLabel(header, text=f"📷 {dev['name']}", font=ctk.CTkFont(size=13, weight="bold"),
                         text_color="#1a202c").pack(side="left", padx=10, pady=5)

            video_frame = ctk.CTkFrame(card, fg_color="black", height=200)
            video_frame.pack(fill="both", expand=True, padx=1, pady=1)
            video_frame.pack_propagate(False)

            label = ctk.CTkLabel(video_frame, text="")
            label.pack(fill="both", expand=True)
            label.bind("<Double-Button-1>", lambda e, d=dev: self.enlarge_camera(d["id"]))

            self.camera_frames[dev["id"]] = label

            thread = CameraThread(dev)
            thread.register_callback(self.update_grid_image)
            thread.start()
            self.camera_threads[dev["id"]] = thread

        for i in range(cols):
            self.grid_container.grid_columnconfigure(i, weight=1)

    def update_grid_image(self, device_id, frame):
        label = self.camera_frames.get(device_id)
        if not label or not label.winfo_exists():
            return
        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(rgb)
            w, h = label.winfo_width(), label.winfo_height()
            if w > 10 and h > 10:
                img = img.resize((w, h), Image.Resampling.LANCZOS)
            else:
                img = img.resize((320, 240), Image.Resampling.LANCZOS)
            ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(img.width, img.height))
            self.root.after(0, lambda: label.configure(image=ctk_img))
            self.camera_images[device_id] = ctk_img
        except Exception as e:
            print(f"Ошибка обновления кадра: {e}")

    def enlarge_camera(self, device_id):
        if device_id not in self.camera_threads:
            messagebox.showerror("Ошибка", "Камера не активна")
            return

        if device_id in self.enlarged_windows:
            win = self.enlarged_windows[device_id]
            if win.winfo_exists():
                win.lift()
                win.focus_force()
                return
            else:
                del self.enlarged_windows[device_id]
                if device_id in self.enlarged_callbacks:
                    self.camera_threads[device_id].unregister_callback(self.enlarged_callbacks[device_id])
                    del self.enlarged_callbacks[device_id]

        win = ctk.CTkToplevel(self.root)
        win.title(f"Увеличенный вид – {self.camera_threads[device_id].device['name']}")
        win.geometry("800x600")
        win.configure(fg_color="#1a1a2e")
        win.protocol("WM_DELETE_WINDOW", lambda: self.close_enlarged_window(device_id))

        label = ctk.CTkLabel(win, text="", fg_color="black")
        label.pack(fill="both", expand=True)

        win.ready = False

        def update_enlarged(dev_id, frame):
            if dev_id != device_id or not win.winfo_exists() or not win.ready:
                return
            try:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                img = Image.fromarray(rgb)
                label.update_idletasks()
                w, h = label.winfo_width(), label.winfo_height()
                if w < 10 or h < 10:
                    return
                img_ratio = img.width / img.height
                label_ratio = w / h
                if img_ratio > label_ratio:
                    new_w, new_h = w, int(w / img_ratio)
                else:
                    new_h, new_w = h, int(h * img_ratio)
                img_resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                ctk_img = ctk.CTkImage(light_image=img_resized, dark_image=img_resized, size=(new_w, new_h))
                label.configure(image=ctk_img)
                win.current_img = ctk_img
            except Exception as e:
                print(f"Ошибка в enlarge: {e}")

        def on_window_ready():
            if win.winfo_exists():
                win.ready = True
                self.camera_threads[device_id].register_callback(update_enlarged)
                self.enlarged_callbacks[device_id] = update_enlarged

        win.after(100, on_window_ready)
        self.enlarged_windows[device_id] = win
        win.focus_force()
        win.lift()

    def close_enlarged_window(self, device_id):
        if device_id in self.enlarged_windows:
            win = self.enlarged_windows[device_id]
            if win.winfo_exists():
                win.destroy()
            del self.enlarged_windows[device_id]
        if device_id in self.enlarged_callbacks and device_id in self.camera_threads:
            self.camera_threads[device_id].unregister_callback(self.enlarged_callbacks[device_id])
            del self.enlarged_callbacks[device_id]

    # ---------- ВКЛАДКА "СОБЫТИЯ" ----------
    def create_logs_view(self):
        self.logs_view = ctk.CTkFrame(self.content_container, fg_color="transparent")

        # Фильтры
        filter_frame = ctk.CTkFrame(self.logs_view, fg_color="transparent")
        filter_frame.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(filter_frame, text="🔍 Фильтры поиска", font=ctk.CTkFont(size=14, weight="bold"),
                     text_color="#64748b").pack(anchor="w", pady=(0, 10))

        row1 = ctk.CTkFrame(filter_frame, fg_color="transparent")
        row1.pack(fill="x", pady=(0, 5))
        ctk.CTkLabel(row1, text="Тип объекта:", text_color="#4a5568").pack(side="left", padx=(0, 10))
        self.log_filter = ctk.CTkComboBox(row1, values=["Все события", "Человек", "Автомобиль", "Животное"],
                                          width=200, height=35, corner_radius=8, command=self.on_filter_change)
        self.log_filter.set("Все события")
        self.log_filter.pack(side="left", padx=(0, 20))

        ctk.CTkLabel(row1, text="Камера:", text_color="#4a5568").pack(side="left", padx=(0, 10))
        devices = get_devices()
        cam_options = ["Все камеры"] + [f"{d['id']}: {d['name']}" for d in devices]
        self.camera_filter = ctk.CTkComboBox(row1, values=cam_options, width=250, height=35,
                                             corner_radius=8, command=self.on_filter_change)
        self.camera_filter.set("Все камеры")
        self.camera_filter.pack(side="left")

        row2 = ctk.CTkFrame(filter_frame, fg_color="transparent")
        row2.pack(fill="x", pady=(10, 0))
        ctk.CTkLabel(row2, text="Дата с:", text_color="#4a5568").pack(side="left", padx=(0, 10))
        self.date_from_entry = ctk.CTkEntry(row2, placeholder_text="ГГГГ-ММ-ДД", width=150, height=35, corner_radius=8)
        self.date_from_entry.pack(side="left", padx=(0, 20))
        ctk.CTkLabel(row2, text="Дата по:", text_color="#4a5568").pack(side="left", padx=(0, 10))
        self.date_to_entry = ctk.CTkEntry(row2, placeholder_text="ГГГГ-ММ-ДД", width=150, height=35, corner_radius=8)
        self.date_to_entry.pack(side="left", padx=(0, 20))

        ctrl_frame = ctk.CTkFrame(row2, fg_color="transparent")
        ctrl_frame.pack(side="right")
        AnimatedButton(ctrl_frame, text="🗑️ Сбросить", command=self.clear_filters, width=100, height=35,
                       corner_radius=8, font=ctk.CTkFont(size=12), fg_color="#ef4444",
                       hover_color="#dc2626").pack(side="left", padx=(0, 10))
        AnimatedButton(ctrl_frame, text="🔄 Обновить", command=self.refresh_logs, height=35, corner_radius=8,
                       font=ctk.CTkFont(size=13), fg_color="#10b981", hover_color="#059669").pack(side="left")

        # Таблица логов
        logs_container = ctk.CTkFrame(self.logs_view, corner_radius=10, fg_color="white",
                                      border_width=1, border_color="#e2e8f0")
        logs_container.pack(fill="both", expand=True)

        headers = ctk.CTkFrame(logs_container, fg_color="#f8fafc", height=45, border_width=1, border_color="#e2e8f0")
        headers.pack(fill="x")
        headers.pack_propagate(False)
        for text, width in [("№", 80), ("Тип объекта", 200), ("Дата и время", 200), ("Камера", 250)]:
            ctk.CTkLabel(headers, text=text, font=ctk.CTkFont(size=12, weight="bold"),
                         text_color="#64748b", width=width).pack(side="left", padx=5)

        self.logs_scroll = ctk.CTkScrollableFrame(logs_container, fg_color="white", height=400)
        self.logs_scroll.pack(fill="both", expand=True, padx=1, pady=1)
        self.logs_container_frame = ctk.CTkFrame(self.logs_scroll, fg_color="transparent")
        self.logs_container_frame.pack(fill="both", expand=True)

        # Пагинация
        info_frame = ctk.CTkFrame(self.logs_view, fg_color="transparent", height=40)
        info_frame.pack(fill="x", pady=(10, 0))
        info_frame.pack_propagate(False)
        self.logs_count_label = ctk.CTkLabel(info_frame, text="Найдено записей: 0", font=ctk.CTkFont(size=12),
                                             text_color="#64748b")
        self.logs_count_label.pack(side="left")

        pag_frame = ctk.CTkFrame(info_frame, fg_color="transparent")
        pag_frame.pack(side="right")
        AnimatedButton(pag_frame, text="◀ Назад", command=self.prev_page, width=80, height=30, corner_radius=6,
                       font=ctk.CTkFont(size=12), fg_color="#3b82f6", hover_color="#2563eb").pack(side="left",
                                                                                                    padx=(0, 5))
        self.page_label = ctk.CTkLabel(pag_frame, text="Страница 1", font=ctk.CTkFont(size=12), text_color="#64748b")
        self.page_label.pack(side="left", padx=10)
        AnimatedButton(pag_frame, text="Вперед ▶", command=self.next_page, width=80, height=30, corner_radius=6,
                       font=ctk.CTkFont(size=12), fg_color="#3b82f6", hover_color="#2563eb").pack(side="left",
                                                                                                    padx=(5, 0))

    def clear_filters(self):
        self.log_filter.set("Все события")
        self.camera_filter.set("Все камеры")
        self.date_from_entry.delete(0, 'end')
        self.date_to_entry.delete(0, 'end')
        self.current_page = 0
        self.refresh_logs()

    def on_filter_change(self, *args):
        self.current_page = 0
        self.refresh_logs()

    def prev_page(self):
        if self.current_page > 0:
            self.current_page -= 1
            self.refresh_logs()

    def next_page(self):
        self.current_page += 1
        self.refresh_logs()

    def refresh_logs(self):
        for widget in self.logs_container_frame.winfo_children():
            widget.destroy()

        obj_type = self.log_filter.get()
        if obj_type == "Все события":
            obj_type = None
        date_from = self.date_from_entry.get().strip() or None
        date_to = self.date_to_entry.get().strip() or None

        cam_val = self.camera_filter.get()
        device_id = None
        if cam_val and cam_val != "Все камеры":
            try:
                device_id = int(cam_val.split(":")[0])
            except:
                pass

        try:
            total = get_detections_count(obj_type, date_from, date_to, device_id)
            self.logs_count_label.configure(text=f"Найдено записей: {total}")
        except Exception as e:
            print(f"Ошибка подсчёта: {e}")
            total = 0

        offset = self.current_page * self.items_per_page
        try:
            logs = get_detections_filtered(limit=self.items_per_page, offset=offset,
                                           object_type=obj_type, date_from=date_from,
                                           date_to=date_to, device_id=device_id)
        except Exception as e:
            print(f"Ошибка получения логов: {e}")
            logs = []

        total_pages = (total + self.items_per_page - 1) // self.items_per_page if total > 0 else 1
        self.page_label.configure(text=f"Страница {self.current_page + 1} из {total_pages}")

        if not logs:
            ctk.CTkLabel(self.logs_container_frame, text="📭 Нет записей для отображения",
                         font=ctk.CTkFont(size=14), text_color="#94a3b8").pack(expand=True, pady=50)
            return

        devices = {d["id"]: d["name"] for d in get_devices()}
        for log in logs:
            card = ctk.CTkFrame(self.logs_container_frame, fg_color="white", height=45,
                                border_width=1, border_color="#e2e8f0")
            card.pack(fill="x")
            card.pack_propagate(False)

            ctk.CTkLabel(card, text=f"#{log['detection_number']}", width=80,
                         text_color="#1a202c").pack(side="left", padx=5)
            ctk.CTkLabel(card, text=log['object_type'], width=200, anchor="w",
                         text_color="#1a202c").pack(side="left", padx=5)
            ctk.CTkLabel(card, text=log['timestamp'], width=200, text_color="#64748b").pack(side="left", padx=5)
            cam_name = devices.get(log["device_id"], f"Камера {log['device_id']}") if log["device_id"] else "Неизвестно"
            ctk.CTkLabel(card, text=f"📷 {cam_name}", width=250, anchor="w",
                         text_color="#64748b").pack(side="left", padx=5)

    # ---------- ВКЛАДКА "НАСТРОЙКИ" ----------
    def create_settings_view(self):
        self.settings_view = ctk.CTkFrame(self.content_container, fg_color="transparent")

        container = ctk.CTkFrame(self.settings_view, corner_radius=10, fg_color="white",
                                 border_width=1, border_color="#e2e8f0")
        container.pack(fill="both", expand=True)
        content = ctk.CTkFrame(container, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=30, pady=30)

        ctk.CTkLabel(content, text="⚙️ Параметры детекции", font=ctk.CTkFont(size=20, weight="bold"),
                     text_color="#1a202c").pack(anchor="w", pady=(0, 20))

        cols = ctk.CTkFrame(content, fg_color="transparent")
        cols.pack(fill="both", expand=True)

        left = ctk.CTkFrame(cols, fg_color="transparent")
        left.pack(side="left", fill="both", expand=True, padx=(0, 15))
        right = ctk.CTkFrame(cols, fg_color="transparent")
        right.pack(side="right", fill="both", expand=True, padx=(15, 0))

        # Тип модели
        ctk.CTkLabel(left, text="Тип модели", font=ctk.CTkFont(size=13), text_color="#64748b").pack(anchor="w", pady=(0, 5))
        self.model_type_var = ctk.StringVar(value=get_setting('model_type') or 'pt')
        ctk.CTkComboBox(left, values=['pt', 'onnx'], variable=self.model_type_var,
                        width=300, height=40, corner_radius=8, state="readonly").pack(anchor="w", pady=(0, 20))

        # Путь к модели
        ctk.CTkLabel(left, text="Путь к модели", font=ctk.CTkFont(size=13), text_color="#64748b").pack(anchor="w", pady=(0, 5))
        path_frame = ctk.CTkFrame(left, fg_color="transparent")
        path_frame.pack(fill="x", pady=(0, 20))
        self.model_path_var = ctk.StringVar(value=get_setting('model_path') or 'yolov8n.pt')
        ctk.CTkEntry(path_frame, textvariable=self.model_path_var, height=40, corner_radius=8).pack(side="left",
                                                                                                      fill="x",
                                                                                                      expand=True,
                                                                                                      padx=(0, 10))
        AnimatedButton(path_frame, text="Обзор", command=self.browse_model_file, width=80, height=40,
                       corner_radius=8, fg_color="#3b82f6", hover_color="#2563eb").pack(side="right")

        # Порог уверенности
        ctk.CTkLabel(right, text="Порог уверенности", font=ctk.CTkFont(size=13), text_color="#64748b").pack(anchor="w", pady=(0, 5))
        conf_frame = ctk.CTkFrame(right, fg_color="transparent")
        conf_frame.pack(fill="x", pady=(0, 20))
        self.conf_var = ctk.DoubleVar(value=float(get_setting('confidence') or 0.5))
        ctk.CTkSlider(conf_frame, from_=0.0, to=1.0, variable=self.conf_var,
                      width=200, height=20, corner_radius=10, command=self.update_conf_label).pack(side="left",
                                                                                                    padx=(0, 15))
        self.conf_label = ctk.CTkLabel(conf_frame, text=f"{self.conf_var.get():.0%}",
                                       font=ctk.CTkFont(size=16, weight="bold"), text_color="#3b82f6")
        self.conf_label.pack(side="left")

        # Частота детекции
        ctk.CTkLabel(right, text="Детекция каждый", font=ctk.CTkFont(size=13), text_color="#64748b").pack(anchor="w", pady=(0, 5))
        det_frame = ctk.CTkFrame(right, fg_color="transparent")
        det_frame.pack(fill="x", pady=(0, 20))
        self.detect_every_var = ctk.IntVar(value=int(get_setting('detect_every_n_frames') or 2))
        ctk.CTkEntry(det_frame, textvariable=self.detect_every_var, width=60, height=40, corner_radius=8).pack(
            side="left", padx=(0, 10))
        ctk.CTkLabel(det_frame, text="кадр(ов)", font=ctk.CTkFont(size=13), text_color="#64748b").pack(side="left")

        # Фильтр классов
        ctk.CTkLabel(content, text="Фильтр классов для детекции", font=ctk.CTkFont(size=13),
                     text_color="#64748b").pack(anchor="w", pady=(10, 5))
        filt_container = ctk.CTkFrame(content, fg_color="transparent")
        filt_container.pack(fill="x", pady=(0, 5))
        filt_entry_frame = ctk.CTkFrame(filt_container, fg_color="transparent")
        filt_entry_frame.pack(side="left", fill="x", expand=True)
        self.filter_classes_var = ctk.StringVar(value=get_setting('filtered_classes') or '')
        ctk.CTkEntry(filt_entry_frame, textvariable=self.filter_classes_var, height=40, corner_radius=8,
                     placeholder_text="Например: person, car, dog").pack(fill="x", expand=True)
        AnimatedButton(filt_container, text="📋 Выбрать классы", command=self.open_class_selector,
                       width=140, height=40, corner_radius=8, fg_color="#8b5cf6", hover_color="#7c3aed").pack(
            side="right", padx=(10, 0))
        ctk.CTkLabel(content, text="Оставьте пустым для детекции всех классов",
                     font=ctk.CTkFont(size=12), text_color="#94a3b8").pack(anchor="w", pady=(5, 20))

        AnimatedButton(content, text="💾 Сохранить настройки", command=self.save_settings,
                       height=45, corner_radius=8, font=ctk.CTkFont(size=14, weight="bold"),
                       fg_color="#10b981", hover_color="#059669").pack(pady=(10, 0))

    def update_conf_label(self, value):
        self.conf_label.configure(text=f"{float(value):.0%}")

    def browse_model_file(self):
        dialog = ctk.CTkToplevel(self.root)
        dialog.title("Выбор модели")
        dialog.geometry("650x500")
        dialog.transient(self.root)
        dialog.configure(fg_color="#ffffff")
        self._center_window(dialog)

        ctk.CTkLabel(dialog, text="🤖 Выбор модели", font=ctk.CTkFont(size=20, weight="bold"),
                     text_color="#1a202c").pack(pady=20)

        scroll = ctk.CTkScrollableFrame(dialog, height=250, fg_color="white")
        scroll.pack(fill="both", expand=True, padx=20, pady=10)

        models_dir = Path.cwd()
        all_models = list(models_dir.glob("**/*.pt")) + list(models_dir.glob("**/*.onnx"))
        if not all_models:
            ctk.CTkLabel(scroll, text="Модели не найдены\n\nИспользуйте стандартную модель",
                         font=ctk.CTkFont(size=13), text_color="#94a3b8").pack(expand=True, pady=50)
        else:
            for model_path in all_models:
                card = ctk.CTkFrame(scroll, fg_color="#f8fafc", border_width=1, border_color="#e2e8f0")
                card.pack(fill="x", pady=5)
                info = ctk.CTkFrame(card, fg_color="transparent")
                info.pack(side="left", fill="both", expand=True, padx=15, pady=10)
                ctk.CTkLabel(info, text=f"📄 {model_path.name}", font=ctk.CTkFont(size=14, weight="bold"),
                             text_color="#1a202c").pack(anchor="w")
                size_mb = model_path.stat().st_size / (1024 * 1024)
                ctk.CTkLabel(info, text=f"💾 {size_mb:.1f} MB", font=ctk.CTkFont(size=11),
                             text_color="#64748b").pack(anchor="w")
                AnimatedButton(card, text="✓ Выбрать", command=lambda p=str(model_path): self.select_model(p, dialog),
                               width=100, height=35, fg_color="#10b981", hover_color="#059669").pack(side="right",
                                                                                                      padx=15, pady=10)

        AnimatedButton(dialog, text="Использовать стандартную модель (yolov8n.pt)",
                       command=lambda: self.select_model("yolov8n.pt", dialog),
                       height=40, fg_color="#3b82f6", hover_color="#2563eb").pack(pady=10)
        AnimatedButton(dialog, text="Отмена", command=dialog.destroy,
                       width=120, height=40, fg_color="#ef4444", hover_color="#dc2626").pack(pady=(0, 20))

    def select_model(self, model_path, dialog):
        self.model_path_var.set(model_path)
        messagebox.showinfo("✅ Модель выбрана", f"Выбрана модель:\n{model_path}")
        dialog.destroy()

    def get_available_classes(self):
        try:
            return get_model_classes()
        except Exception as e:
            print(f"Ошибка получения классов: {e}")
            return [
                'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat',
                'traffic light', 'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat',
                'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra', 'giraffe', 'backpack',
                'umbrella', 'handbag', 'tie', 'suitcase', 'frisbee', 'skis', 'snowboard', 'sports ball',
                'kite', 'baseball bat', 'baseball glove', 'skateboard', 'surfboard', 'tennis racket',
                'bottle', 'wine glass', 'cup', 'fork', 'knife', 'spoon', 'bowl', 'banana', 'apple',
                'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake',
                'chair', 'couch', 'potted plant', 'bed', 'dining table', 'toilet', 'tv', 'laptop',
                'mouse', 'remote', 'keyboard', 'cell phone', 'microwave', 'oven', 'toaster', 'sink',
                'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear', 'hair drier', 'toothbrush'
            ]

    def categorize_classes(self, classes):
        categories = {
            " Люди": [], " Транспорт": [], " Животные": [], " Еда": [],
            " Предметы": [], " Спорт": [], " Военная техника": [], " Прочее": []
        }
        people_kw = ['person', 'man', 'woman', 'child', 'human']
        vehicle_kw = ['car', 'truck', 'bus', 'motorcycle', 'bicycle', 'train', 'airplane', 'boat', 'vehicle']
        animal_kw = ['bird', 'cat', 'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra', 'giraffe', 'animal']
        food_kw = ['apple', 'banana', 'orange', 'broccoli', 'carrot', 'pizza', 'cake', 'sandwich', 'hot dog', 'food',
                   'fruit', 'vegetable', 'donut']
        sport_kw = ['sports', 'ball', 'kite', 'bat', 'glove', 'skateboard', 'surfboard', 'tennis', 'frisbee', 'ski',
                    'snowboard']
        furniture_kw = ['chair', 'couch', 'bed', 'table', 'desk', 'cabinet', 'shelf', 'furniture', 'bench']
        electronic_kw = ['tv', 'laptop', 'mouse', 'keyboard', 'phone', 'computer', 'electronic', 'remote', 'microwave',
                         'oven', 'toaster', 'refrigerator', 'cell phone']
        military_kw = ['military', 'tank']

        for cls in classes:
            lower = cls.lower()
            if any(kw in lower for kw in people_kw):
                categories[" Люди"].append(cls)
            elif any(kw in lower for kw in vehicle_kw):
                categories[" Транспорт"].append(cls)
            elif any(kw in lower for kw in animal_kw):
                categories[" Животные"].append(cls)
            elif any(kw in lower for kw in food_kw):
                categories[" Еда"].append(cls)
            elif any(kw in lower for kw in sport_kw):
                categories[" Спорт"].append(cls)
            elif any(kw in lower for kw in furniture_kw) or any(kw in lower for kw in electronic_kw):
                categories[" Предметы"].append(cls)
            elif any(kw in lower for kw in military_kw):
                categories[" Военная техника"].append(cls)
            else:
                categories[" Прочее"].append(cls)
        return {k: v for k, v in categories.items() if v}

    def open_class_selector(self):
        dialog = ctk.CTkToplevel(self.root)
        dialog.title("Выбор классов для детекции")
        dialog.geometry("750x650")
        dialog.transient(self.root)
        dialog.configure(fg_color="#ffffff")
        self._center_window(dialog)

        title_frame = ctk.CTkFrame(dialog, fg_color="transparent")
        title_frame.pack(fill="x", padx=25, pady=(25, 15))
        ctk.CTkLabel(title_frame, text="📋 Допустимые классы объектов",
                     font=ctk.CTkFont(size=22, weight="bold"), text_color="#1a202c").pack(side="left")
        ctrl = ctk.CTkFrame(title_frame, fg_color="transparent")
        ctrl.pack(side="right")
        AnimatedButton(ctrl, text="✓ Выбрать всё", command=lambda: self.select_all_classes(dialog),
                       width=130, height=38, corner_radius=8, fg_color="#3b82f6", hover_color="#2563eb",
                       font=ctk.CTkFont(size=13)).pack(side="left", padx=(0, 10))
        AnimatedButton(ctrl, text="✗ Очистить всё", command=lambda: self.clear_all_classes(dialog),
                       width=130, height=38, corner_radius=8, fg_color="#ef4444", hover_color="#dc2626",
                       font=ctk.CTkFont(size=13)).pack(side="left")

        ctk.CTkLabel(dialog, text="Выберите классы, которые будут детектироваться. Невыбранные классы будут игнорироваться.",
                     font=ctk.CTkFont(size=13), text_color="#64748b").pack(pady=(0, 15), padx=25)

        model_path = get_setting('model_path') or 'стандартная модель'
        ctk.CTkLabel(dialog, text=f"🤖 Классы из загруженной модели: {os.path.basename(model_path)}",
                     font=ctk.CTkFont(size=12), text_color="#3b82f6").pack(pady=(0, 10), padx=25)

        search_frame = ctk.CTkFrame(dialog, fg_color="transparent")
        search_frame.pack(fill="x", padx=25, pady=(0, 15))
        search_entry = ctk.CTkEntry(search_frame, placeholder_text="🔍 Поиск класса...", height=40,
                                    corner_radius=8, font=ctk.CTkFont(size=14), border_width=1,
                                    border_color="#e2e8f0")
        search_entry.pack(fill="x")

        classes_container = ctk.CTkScrollableFrame(dialog, height=380, fg_color="#ffffff",
                                                   border_width=1, border_color="#e2e8f0", corner_radius=10)
        classes_container.pack(fill="both", expand=True, padx=25, pady=10)

        current_filter = self.filter_classes_var.get()
        selected_set = set(c.strip().lower() for c in current_filter.split(',')) if current_filter else set()
        available = self.get_available_classes()
        categories = self.categorize_classes(available)

        inner = ctk.CTkFrame(classes_container, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=15, pady=15)

        class_vars = {}
        class_widgets = {}

        for cat_name, class_list in categories.items():
            ctk.CTkLabel(inner, text=f"{cat_name} ({len(class_list)})", font=ctk.CTkFont(size=15, weight="bold"),
                         text_color="#1e293b").pack(anchor="w", pady=(15, 5))
            ctk.CTkFrame(inner, height=1, fg_color="#e2e8f0").pack(fill="x", pady=(0, 10))
            grid = ctk.CTkFrame(inner, fg_color="transparent")
            grid.pack(fill="x", pady=(0, 10))

            for i, cls in enumerate(sorted(class_list)):
                var = ctk.BooleanVar(value=cls in selected_set)
                class_vars[cls] = var
                cb = ctk.CTkCheckBox(grid, text=cls.replace('_', ' ').title(), variable=var,
                                     font=ctk.CTkFont(size=13), checkbox_width=22, checkbox_height=22,
                                     corner_radius=6, border_width=2, text_color="#334155",
                                     fg_color="#3b82f6", hover_color="#2563eb", border_color="#cbd5e1")
                cb.grid(row=i // 4, column=i % 4, padx=8, pady=6, sticky="w")
                class_widgets[cls] = cb
            for i in range(4):
                grid.grid_columnconfigure(i, weight=1)

        def on_search(*args):
            text = search_entry.get().lower()
            for cls, w in class_widgets.items():
                if text in cls.lower():
                    w.grid()
                else:
                    w.grid_remove()

        search_entry.bind('<KeyRelease>', on_search)

        dialog.class_vars = class_vars

        btn_frame = ctk.CTkFrame(dialog, fg_color="transparent")
        btn_frame.pack(pady=20)
        AnimatedButton(btn_frame, text="✓ Применить", command=lambda: self.apply_class_selection(dialog),
                       width=160, height=45, corner_radius=8, font=ctk.CTkFont(size=14, weight="bold"),
                       fg_color="#10b981", hover_color="#059669").pack(side="left", padx=(0, 15))
        AnimatedButton(btn_frame, text="✕ Отмена", command=dialog.destroy,
                       width=160, height=45, corner_radius=8, font=ctk.CTkFont(size=14),
                       fg_color="#64748b", hover_color="#475569").pack(side="left")

    def select_all_classes(self, dialog):
        if hasattr(dialog, 'class_vars'):
            for var in dialog.class_vars.values():
                var.set(True)

    def clear_all_classes(self, dialog):
        if hasattr(dialog, 'class_vars'):
            for var in dialog.class_vars.values():
                var.set(False)

    def apply_class_selection(self, dialog):
        if hasattr(dialog, 'class_vars'):
            selected = [name for name, var in dialog.class_vars.items() if var.get()]
            self.filter_classes_var.set(', '.join(selected))
            msg = f"Выбрано классов: {len(selected)}" if selected else "Будут детектироваться все доступные классы."
            messagebox.showinfo("✅ Классы выбраны", msg)
        dialog.destroy()

    def save_settings(self):
        try:
            set_setting('model_type', self.model_type_var.get())
            set_setting('model_path', self.model_path_var.get())
            set_setting('confidence', str(self.conf_var.get()))
            set_setting('detect_every_n_frames', str(self.detect_every_var.get()))
            set_setting('filtered_classes', self.filter_classes_var.get())
            messagebox.showinfo("✅ Настройки", "Настройки сохранены")
            self.refresh_camera_grid()
        except Exception as e:
            messagebox.showerror("❌ Ошибка", f"Не удалось сохранить настройки:\n{str(e)}")

    # ---------- ДИАЛОГ ДОБАВЛЕНИЯ УСТРОЙСТВА ----------
    def add_device_dialog(self):
        dialog = ctk.CTkToplevel(self.root)
        dialog.title("Добавление устройства")
        dialog.geometry("520x620")
        dialog.transient(self.root)
        dialog.configure(fg_color="#ffffff")
        self._center_window(dialog)

        content = ctk.CTkFrame(dialog, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=20, pady=20)

        ctk.CTkLabel(content, text="➕ Добавление новой камеры", font=ctk.CTkFont(size=18, weight="bold"),
                     text_color="#1a202c").pack(pady=(0, 20))

        ctk.CTkLabel(content, text="Название камеры", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        name_entry = ctk.CTkEntry(content, height=40, placeholder_text="Введите название")
        name_entry.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(content, text="Тип источника", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        type_var = tk.StringVar(value="webcam")
        type_frame = ctk.CTkFrame(content, fg_color="transparent")
        type_frame.pack(fill="x", pady=(0, 15))
        ctk.CTkRadioButton(type_frame, text="Веб-камера", variable=type_var, value="webcam",
                           text_color="#1a202c").pack(side="left", padx=(0, 15))
        ctk.CTkRadioButton(type_frame, text="IP-камера", variable=type_var, value="ip",
                           text_color="#1a202c").pack(side="left", padx=(0, 15))
        ctk.CTkRadioButton(type_frame, text="Автопоиск", variable=type_var, value="auto",
                           text_color="#1a202c").pack(side="left")

        ip_frame = ctk.CTkFrame(content, fg_color="transparent")
        ctk.CTkLabel(ip_frame, text="URL потока", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        url_entry = ctk.CTkEntry(ip_frame, height=40, placeholder_text="rtsp://...")
        url_entry.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(ip_frame, text="Логин (опционально)", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        login_entry = ctk.CTkEntry(ip_frame, height=40)
        login_entry.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(ip_frame, text="Пароль", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        pass_entry = ctk.CTkEntry(ip_frame, height=40, show="•")
        pass_entry.pack(fill="x", pady=(0, 10))

        auto_frame = ctk.CTkFrame(content, fg_color="transparent")
        ctk.CTkLabel(auto_frame, text="IP адрес", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        auto_ip = ctk.CTkEntry(auto_frame, height=40, placeholder_text="192.168.1.100")
        auto_ip.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(auto_frame, text="Порт", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        auto_port = ctk.CTkEntry(auto_frame, height=40, placeholder_text="80")
        auto_port.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(auto_frame, text="Логин", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        auto_login = ctk.CTkEntry(auto_frame, height=40)
        auto_login.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(auto_frame, text="Пароль", text_color="#4a5568").pack(anchor="w", pady=(0, 5))
        auto_pass = ctk.CTkEntry(auto_frame, height=40, show="•")
        auto_pass.pack(fill="x", pady=(0, 10))
        auto_status = ctk.CTkLabel(auto_frame, text="", text_color="#3b82f6")
        auto_status.pack(pady=5)

        def on_type_change(*args):
            ip_frame.pack_forget()
            auto_frame.pack_forget()
            if type_var.get() == "ip":
                ip_frame.pack(fill="x", pady=(0, 15))
            elif type_var.get() == "auto":
                auto_frame.pack(fill="x", pady=(0, 15))

        type_var.trace('w', on_type_change)
        on_type_change()

        def on_save():
            name = name_entry.get().strip()
            if not name:
                messagebox.showerror("Ошибка", "Введите название")
                return
            dev_type = type_var.get()
            if dev_type == "webcam":
                add_device(name, "webcam")
                dialog.destroy()
                self.refresh_devices_list()
                self.refresh_camera_grid()
            elif dev_type == "ip":
                url = url_entry.get().strip()
                if not url:
                    messagebox.showerror("Ошибка", "Введите URL")
                    return
                add_device(name, "ip", url, login_entry.get().strip() or None,
                           pass_entry.get().strip() or None)
                dialog.destroy()
                self.refresh_devices_list()
                self.refresh_camera_grid()
            elif dev_type == "auto":
                ip = auto_ip.get().strip()
                if not ip:
                    messagebox.showerror("Ошибка", "Введите IP адрес")
                    return
                port = auto_port.get().strip() or "80"
                username = auto_login.get().strip() or None
                password = auto_pass.get().strip() or None
                auto_status.configure(text="🔍 Поиск потока...")
                dialog.update()

                def search():
                    found = find_stream_url(ip, port, username, password, timeout=5)
                    if found:
                        add_device(name, "ip", found, username, password)
                        dialog.after(0, dialog.destroy)
                        dialog.after(0, self.refresh_devices_list)
                        dialog.after(0, self.refresh_camera_grid)
                    else:
                        dialog.after(0, lambda: auto_status.configure(text="❌ Не удалось найти поток",
                                                                      text_color="#ef4444"))

                threading.Thread(target=search, daemon=True).start()

        btn_frame = ctk.CTkFrame(content, fg_color="transparent")
        btn_frame.pack(pady=(20, 0))
        AnimatedButton(btn_frame, text="💾 Сохранить", command=on_save, width=120, height=40,
                       fg_color="#10b981", hover_color="#059669").pack(side="left", padx=(0, 10))
        AnimatedButton(btn_frame, text="Отмена", command=dialog.destroy, width=120, height=40,
                       fg_color="#ef4444", hover_color="#dc2626").pack(side="left")

        dialog.focus_force()
        dialog.lift()

    # ---------- ВСПОМОГАТЕЛЬНЫЕ МЕТОДЫ ----------
    def _center_window(self, window):
        window.update_idletasks()
        x = self.root.winfo_x() + (self.root.winfo_width() - window.winfo_width()) // 2
        y = self.root.winfo_y() + (self.root.winfo_height() - window.winfo_height()) // 2
        window.geometry(f"+{x}+{y}")
        
    def stop_all_threads(self):
        for dev_id, thread in list(self.camera_threads.items()):
            thread.stop()
            thread.join(timeout=2)
            if thread.is_alive():
                print(f"Поток камеры {dev_id} не завершился, принудительно...")
                # Демонический поток всё равно завершится при выходе из процесса
        self.camera_threads.clear()

    def stop_all_threads(self):
        for dev_id, thread in self.camera_threads.items():
            thread.stop()
            thread.join(timeout=2)
        self.camera_threads.clear()

    def on_closing(self):
        self.stop_all_threads()
        self.root.destroy()


if __name__ == "__main__":
    root = ctk.CTk()
    app = ModernCameraApp(root)
    root.mainloop()