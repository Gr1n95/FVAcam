import customtkinter as ctk
from tkinter import filedialog, messagebox
import tkinter as tk  # для временного окна
from database import init_db, get_setting, set_setting
from gui import ModernCameraApp
import os

def main():
    # Инициализируем базу данных
    init_db()
    
    # Проверяем, указана ли модель в настройках и существует ли файл
    model_path = get_setting('model_path')
    
    if not model_path or not os.path.exists(model_path):
        # Создаем временное Tk окно для диалога, чтобы избежать конфликтов с CTk
        temp_root = tk.Tk()
        temp_root.withdraw()
        
        msg = ("Модель не найдена. выберите файл модели (.pt или .onnx).\n"
               "Вы можете скачать стандартную модель yolov8n.pt или использовать свою.")
        messagebox.showinfo("Выбор модели", msg)

        filetypes = [
            ("Модели YOLO", "*.pt *.onnx"), 
            ("PyTorch модели", "*.pt"),
            ("ONNX модели", "*.onnx"),
            ("Все файлы", "*.*")
        ]
        
        new_path = filedialog.askopenfilename(
            title="Выберите файл модели", 
            filetypes=filetypes
        )
        
        if not new_path:
            # Используем стандартную модель по умолчанию
            set_setting('model_type', 'pt')
            set_setting('model_path', 'yolov8n.pt')
            messagebox.showwarning(
                "Внимание", 
                "Модель не выбрана. Будет использоваться yolov8n.pt при наличии."
            )
        else:
            # Определяем тип по расширению
            ext = os.path.splitext(new_path)[1].lower()
            if ext == '.pt':
                set_setting('model_type', 'pt')
            elif ext == '.onnx':
                set_setting('model_type', 'onnx')
            else:
                messagebox.showerror(
                    "Ошибка", 
                    "Неподдерживаемый формат модели. Выберите .pt или .onnx"
                )
                temp_root.destroy()
                return
            set_setting('model_path', new_path)
        
        temp_root.destroy()
    
    # Создаем главное окно с customtkinter
    root = ctk.CTk()
    
    # Создаем приложение
    app = ModernCameraApp(root)
    
    def on_closing():
        """Обработчик закрытия окна"""
        print("Закрытие приложения...")
        # app.stop_all_threads уже вызывается в gui.on_closing
        root.destroy()
    
    root.protocol("WM_DELETE_WINDOW", on_closing)
    
    # Запускаем главный цикл
    root.mainloop()

if __name__ == "__main__":
    main()