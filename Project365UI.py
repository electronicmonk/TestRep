import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import threading
import time
import datetime
import os

# Try to import tkinterdnd2 for drag and drop support
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    HAS_DND = True
except ImportError:
    HAS_DND = False

# Import functions from your existing files
from photoexperiment import (
    check_llm_status,
    generic_image_request,
    claude_image_request,
    gemini_image_request,
    parse_photo_analysis,
    COMBINED_PHOTO_PROMPT,
    PHOTO_ANALYSIS_SCHEMA,
    get_photo_details2,
    make_square,
    reveal_in_file_manager,
    calculate_days_passed,
    add_row_to_excel
)

# --- Configuration for easy modification (Requirement 2 & 3) ---
LLM_SERVERS = {
    "Ollama": {
        "default_ip": "localhost",
        "port": 11434,
        "model": "gemma4"
    },
    "LM Studio": {
        "default_ip": "localhost",
        "port": 1234,
        "model": "gemma4"
    },
    "llama.cpp": {
        "default_ip": "localhost",
        "port": 8080,
        "model": "gemma4"
    },
    # Cloud API: the IP and port are not used. Needs ANTHROPIC_API_KEY or `ant auth login`.
    "Claude": {
        "default_ip": "api.anthropic.com",
        "port": None,
        "model": "claude-opus-5-5"
    },
    "Gemini": {
        "default_ip": "generativelanguage.googleapis.com",
        "port": None,
        "model": "gemini-3.8-flash"
    }
}

# Cloud APIs: they use an API key, so the IP and port don't apply.
CLOUD_REQUESTS = {
    "Claude": claude_image_request,
    "Gemini": gemini_image_request,
}


class PhotoUploadGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Project 365 - Photo Uploader")
        self.root.geometry("700x850")
        self.stop_requested = False

        # Variables
        self.selected_image = tk.StringVar()
        self.selected_xlsx = tk.StringVar()
        self.selected_server = tk.StringVar(value=list(LLM_SERVERS.keys())[0])
        self.server_ip = tk.StringVar(value=LLM_SERVERS[list(LLM_SERVERS.keys())[0]]["default_ip"])
        self.server_ip.trace_add("write", lambda *args: self._update_connection_status())
        self.selected_model = tk.StringVar()
        self.sheet_name = tk.StringVar(value="Photos")
        # the default row is set to the number of days passed since 2026-04-11 plus 2,
        # which is the starting point for the project
        self.row_val = tk.StringVar(value=str(calculate_days_passed(2026, 4, 11) + 2))
        self.col_val = tk.StringVar(value="3")

        self._setup_ui()

    def _setup_ui(self):
        main_frame = ttk.Frame(self.root, padding="20")
        main_frame.pack(fill=tk.BOTH, expand=True)

        # --- LLM Server Section ---

        server_frame = ttk.LabelFrame(main_frame, text="LLM Server Settings", padding="10")
        server_frame.pack(fill=tk.X, pady=10)

        # Column 0 & 1: Server Selection
        ttk.Label(server_frame, text="Server:").grid(row=0, column=0, sticky=tk.W)
        self.server_menu = ttk.Combobox(server_frame, textvariable=self.selected_server,
                                        values=list(LLM_SERVERS.keys()), state="readonly")
        self.server_menu.grid(row=0, column=1, padx=5, pady=5)
        self.server_menu.bind("<<ComboboxSelected>>", self._on_server_change)

        # Column 2 & 3: IP Address
        ttk.Label(server_frame, text="IP Address:").grid(row=0, column=2, sticky=tk.W, padx=10)
        self.ip_entry = ttk.Entry(server_frame, textvariable=self.server_ip)
        self.ip_entry.grid(row=0, column=3, padx=5, pady=5)

        # Column 4 & 5: Model Selection (FIXED COLUMNS)
        ttk.Label(server_frame, text="Model:").grid(row=1, column=0, sticky=tk.W, padx=5)
        self.model_menu = ttk.Combobox(server_frame, textvariable=self.selected_model, state="readonly")
        self.model_menu.grid(row=1, column=1, padx=5, pady=5)

        # Column 6: Status Label (FIXED COLUMN from 4 to 6)
        self.status_label = ttk.Label(server_frame, text="Checking status...", foreground="gray")
        self.status_label.grid(row=0, column=6, padx=10)

        # --- File Selection Section ---
        files_frame = ttk.LabelFrame(main_frame, text="Files (Drag & Drop or Browse)", padding="10")
        files_frame.pack(fill=tk.X, pady=10)

        # Image File
        ttk.Label(files_frame, text="Image:").grid(row=0, column=0, sticky=tk.W)
        self.img_entry = ttk.Entry(files_frame, textvariable=self.selected_image, width=50)
        self.img_entry.grid(row=0, column=1, padx=5, pady=5)
        self._make_droppable(self.img_entry)
        ttk.Button(files_frame, text="Browse", command=self._browse_image).grid(row=0, column=2, padx=5)

        # Excel File
        ttk.Label(files_frame, text="Excel:").grid(row=1, column=0, sticky=tk.W)
        self.xlsx_entry = ttk.Entry(files_frame, textvariable=self.selected_xlsx, width=50)
        self.xlsx_entry.grid(row=1, column=1, padx=5, pady=5)
        self._make_droppable(self.xlsx_entry)
        ttk.Button(files_frame, text="Browse", command=self._browse_xlsx).grid(row=1, column=2, padx=5)

        # --- Excel Details Section ---
        detail_frame = ttk.LabelFrame(main_frame, text="Excel Positioning", padding="10")
        detail_frame.pack(fill=tk.X, pady=10)

        ttk.Label(detail_frame, text="Sheet Name:").grid(row=0, column=0, sticky=tk.W)
        ttk.Entry(detail_frame, textvariable=self.sheet_name).grid(row=0, column=1, padx=5, pady=5, sticky=tk.W)

        ttk.Label(detail_frame, text="Row (Optional):").grid(row=1, column=0, sticky=tk.W)
        ttk.Entry(detail_frame, textvariable=self.row_val).grid(row=1, column=1, padx=5, pady=5, sticky=tk.W)

        ttk.Label(detail_frame, text="Col (Optional):").grid(row=2, column=0, sticky=tk.W)
        ttk.Entry(detail_frame, textvariable=self.col_val).grid(row=2, column=1, padx=5, pady=5, sticky=tk.W)

        # --- Control Button ---
        self.start_btn = ttk.Button(main_frame, text="START UPLOAD PROCESS", command=self._start_thread)
        self.start_btn.pack(pady=20)
        self.stop_btn = ttk.Button(main_frame, text="STOP PROCESS", command=self._request_stop, state="disabled")
        self.stop_btn.pack(pady=5)

        # --- Output Log ---
        ttk.Label(main_frame, text="Process Log:").pack(anchor=tk.W)
        self.log_area = tk.Text(main_frame, height=20, width=80, state="disabled", font=("Consolas", 9))
        self.log_area.pack(fill=tk.BOTH, expand=True)

        # Initial status check
        self._update_connection_status()

    def _make_droppable(self, widget):
        if HAS_DND:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind('<<Drop>>', lambda e: self._handle_drop(e, widget))

    def _handle_drop(self, event, widget):
        # Remove curly braces that Windows sometimes adds to paths with spaces
        path = event.data.strip('{}')
        if widget == self.img_entry:
            self.selected_image.set(path)
        else:
            self.selected_xlsx.set(path)

    def _browse_image(self):
        path = filedialog.askopenfilename(filetypes=[("Image files", "*.jpg *.jpeg *.png")])
        if path: self.selected_image.set(path)

    def _browse_xlsx(self):
        path = filedialog.askopenfilename(filetypes=[("Excel files", "*.xlsx")])
        if path: self.selected_xlsx.set(path)

    def _on_server_change(self, event):
        server_name = self.selected_server.get()
        #self.server_ip.set(LLM_SERVERS[server_name]["default_ip"])
        # The IP field doesn't apply to cloud APIs
        self.ip_entry.config(state="disabled" if server_name in CLOUD_REQUESTS else "normal")
        # Clear the model list so models from the previous server aren't offered
        self.model_menu['values'] = []
        self.selected_model.set("")
        self._update_connection_status()



#    def _update_connection_status(self):
#        server_name = self.selected_server.get()
#        ip = self.server_ip.get()
#
#        def check():
#            res = check_llm_status(server_name, ip)
#            color = "green" if res["online"] else "red"
#            text = "● Online" if res["online"] else "● Offline"
#
#            # Update status label
#            self.root.after(0, lambda: self.status_label.config(text=text, foreground=color))
#
#            # NEW: If online, refresh the model list
#            if res["online"]:
#                from photoexperiment import get_available_models  # Ensure it's imported
#                models = get_available_models(server_name, ip)
#                if models:
#                    self.root.after(0, lambda: self._update_model_dropdown(models))
#
#        threading.Thread(target=check, daemon=True).start()

    def _update_connection_status(self):
        # Cancel any previous pending check to avoid spamming threads
        if hasattr(self, "_status_timer"):
            self.root.after_cancel(self._status_timer)

        def perform_check():
            server_name = self.selected_server.get()
            ip = self.server_ip.get()

            # Only attempt check if the IP is not empty
            if not ip:
                return

            res = check_llm_status(server_name, ip)
            color = "green" if res["online"] else "red"
            text = "● Online" if res["online"] else "● Offline"
            self.root.after(0, lambda: self.status_label.config(text=text, foreground=color))
            # 2. NEW: If online, fetch models and populate the dropdown
            if res["online"]:
                from photoexperiment import get_available_models
                models = get_available_models(server_name, ip)
                if models:
                    self.root.after(0, lambda: self._update_model_dropdown(models))
                else:
                    self.log(f"Server online, but no models found on {server_name}.")

        # Delay the execution by 500ms (Debounce)
        self._status_timer = self.root.after(500, lambda: threading.Thread(target=perform_check, daemon=True).start())

    def _update_model_dropdown(self, models):
        #def check():
        #    try:
        #        # Logic to update the combo box values
        #        self.root.after(0, lambda: self.model_menu.config(values=models))
        #        self.root.after(0, lambda: self.model_menu.set(models[0] if models else ""))
        #    except Exception as e:
        #        print(f"Error updating dropdown: {e}")

        """Helper to update the combobox values and set a default selection."""
        self.model_menu['values'] = models
        if not self.selected_model.get() or self.selected_model.get() not in models:
            self.selected_model.set(models[0])  # Default to first available model

        #threading.Thread(target=check, daemon=True).start()

    def log(self, message):
        self.log_area.config(state="normal")
        self.log_area.insert(tk.END, f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {message}\n")
        self.log_area.see(tk.END)
        self.log_area.config(state="disabled")

    def _start_thread(self):
        # Validate basic inputs
        if not self.selected_image.get() or not self.selected_xlsx.get():
            messagebox.showerror("Error", "Please select both image and excel files.")
            return

        self.stop_requested = False
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")  # Enable Stop button
        threading.Thread(target=self._run_process, daemon=True).start()

    def _request_stop(self):
        """Triggered by the stop button; asks for confirmation before signaling the thread."""
        if messagebox.askyesno("Confirm Stop", "Are you sure you want to stop the process?"):
            self.log("🛑 Stop requested by user. Finishing current step and exiting...")
            self.stop_requested = True

    def _run_process(self):
        start_time = time.perf_counter()
        img_path = self.selected_image.get()
        if not os.path.isfile(img_path):
            self.log(f"Error: Image file '{img_path}' does not exist.")
            self.root.after(0, lambda: messagebox.showerror("File Error", f"Image file '{img_path}' does not exist."))
            self.root.after(0, lambda: self.start_btn.config(state="normal"))
            return
        xlsx_path = self.selected_xlsx.get()
        if not os.path.isfile(xlsx_path):
            self.log(f"Error: Excel file '{xlsx_path}' does not exist.")
            self.root.after(0, lambda: messagebox.showerror("File Error", f"Excel file '{xlsx_path}' does not exist."))
            self.root.after(0, lambda: self.start_btn.config(state="normal"))
            return
        sheet = self.sheet_name.get()
        print(f"Sheet: {sheet}")
        # Parse optional row/col
        row = int(self.row_val.get()) if self.row_val.get() else None
        col = int(self.col_val.get()) if self.col_val.get() else None
        try:
            # 1. Connectivity Check
            server_name = self.selected_server.get()
            ip = self.server_ip.get()
            status = check_llm_status(server_name, ip)

            if not status["online"]:
                self.log(f"FAIL: LLM Server {server_name} at {ip} is offline.")
                self.root.after(0, lambda: messagebox.showerror("Connection Error", "LLM Server is offline."))
                self.root.after(0, lambda: self.start_btn.config(state="normal"))
                return

            # 2. Image Processing (The "what full_upload_process_output does" part)
            if self.stop_requested:
                self.log("Process stopped by user.")
                return
            self.log("Starting upload process...")

            # EXIF Data
            self.log("Extracting EXIF details...")
            exif_data = get_photo_details2(img_path)
            self.log(exif_data)
            print(type(exif_data))
            # Image Formatting
            self.log("Creating square version of image...")
            padded_name = make_square(img_path)
            reveal_in_file_manager(img_path)

            # LLM Requests
            #model = LLM_SERVERS[server_name]["model"]
            model = self.selected_model.get()
            if not model:
                self.log("FAIL: No LLM model selected.")
                self.root.after(0, lambda: messagebox.showerror("Error", "Please select a model from the list."))
                self.root.after(0, lambda: self.start_btn.config(state="normal"))
                return

            prompts = {
                "Genre": "You are an expert photography critic and genre classifier. Analyze the provided image and determine the primary genre of photography. Your output must be concise and contain only the name of the genre. No preamble.",
                "Description": "You a professional photography critique. Describe what you see in this image, in one paragraph. It should be no more than one short sentence. Don't use superlatives",
                "Keywords": "You are an expert computer vision assistant. Analyze this image and list every distinct, primary object you can see. Respond ONLY with a comma-separated list of object names.",
                "Location": "Analyse the image and determine the location. The output should be strictly formated as country, location, site. If any of the items cannot be determined, replace it with 'undetermined'."
            }

            results = {}
            server_name = self.selected_server.get()
            ip = self.server_ip.get()
            port = LLM_SERVERS[server_name]["port"]
            if server_name in CLOUD_REQUESTS:
                target_url = None
            elif server_name == "Ollama":
                target_url = f"http://{ip}:{port}/api/generate"
            else:
                target_url = f"http://{ip}:{port}/v1/chat/completions"

            def ask(prompt, json_schema=None):
                if server_name in CLOUD_REQUESTS:
                    return CLOUD_REQUESTS[server_name](img_path, model, prompt, json_schema=json_schema)
                return generic_image_request(img_path, model, prompt, url=target_url, json_schema=json_schema)

            # One request for all four fields: the image is sent (and billed) once instead of four times.
            self.log("Requesting genre, description, keywords and location from LLM (single request)...")
            combined = parse_photo_analysis(ask(COMBINED_PHOTO_PROMPT, json_schema=PHOTO_ANALYSIS_SCHEMA))
            if combined:
                results = combined
                for key, res in results.items():
                    self.log(f"  -> {key}: {res}")
            else:
                # Servers or models without JSON-schema support: fall back to one prompt per field.
                self.log("Combined reply unusable on this server/model; falling back to separate requests.")
                for key, prompt in prompts.items():
                    if self.stop_requested:
                        self.log("Process stopped by user during LLM requests.")
                        return
                    self.log(f"Requesting {key} from LLM...")
                    res = ask(prompt)
                    results[key] = res
                    if res:
                        self.log(f"  -> {key}: {res}")

            # 3. Prepare Data for Excel
            self.log("Preparing data for Excel...")

            # Convert keywords to list
            keywords_list = []

            if results["Keywords"]:
                keywords_list = [k.strip() for k in results["Keywords"].split(',') if k.strip()]


            values_list = [
                exif_data.get("Camera", ""),
                exif_data.get("Lens", ""),
                float(exif_data.get("FL", 0)),
                float(exif_data.get("EFL", 0)),
                results["Genre"] if results["Genre"] else " ",
                datetime.datetime.strptime(exif_data.get("Date Taken", "2000-01-01"), "%Y-%m-%d"),
                datetime.datetime.strptime(exif_data.get("Date Posted", "2000-01-01"), "%Y-%m-%d"),
                exif_data.get("Day Of Week", ""),
                datetime.datetime.strptime(exif_data.get("Time Posted", "00:00:00"), "%H:%M:%S"),
                results["Location"] if results["Location"] else "undetermined",
                img_path
            ]
            self.log("Done preparing basic data")
            values_list.append(results["Description"] if results["Description"] else " ")
            if keywords_list:
                values_list.extend(keywords_list)
            else:
                values_list.append(" ")
            if self.stop_requested:
                self.log("Process stopped by user before writing to Excel.")
                return
            # 4. Write to Excel

            self.log("Updating XLSX file...")
            excel_res = add_row_to_excel(
                file_name=xlsx_path,
                sheet_name=sheet,
                values=values_list,
                row_number=row,
                col_number=col
            )

            if excel_res["status"] == "success":
                self.log(f"SUCCESS: {excel_res['message']}")
                # Display readable info to user (Requirement 6)
                summary = (f"\n--- Added Information ---\n"
                           f"Genre: {results['Genre']}\n"
                           f"Desc: {results['Description']}\n"
                           f"Loc: {results['Location']}\n"
                           f"Keywords: {', '.join(keywords_list)}")
                self.log(summary)
                self.root.after(0, lambda: messagebox.showinfo("Success", "Excel updated successfully!"))
            else:
                self.log(f"FAIL: {excel_res['message']}")
                self.root.after(0, lambda: messagebox.showerror("Excel Error", excel_res['message']))

        except Exception as e:
            self.log(f"CRITICAL ERROR: {str(e)}")
            self.root.after(0, lambda: messagebox.showerror("Error", f"An unexpected error occurred: {e}"))

        finally:
            end_time = time.perf_counter()
            self.log(f"Total process time: {end_time - start_time:.2f} seconds")
            self.root.after(0, lambda: self.start_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))

if __name__ == "__main__":
    # Use TkinterDnD if available, otherwise standard Tk
    if HAS_DND:
        root = TkinterDnD.Tk()
    else:
        root = tk.Tk()
        print("tkinterdnd2 not found. Drag-and-drop disabled. Use Browse buttons.")
    try:
        root.iconbitmap("PROJECT365.ico")
    except tk.TclError:
        print("PROJECT365.ico not found; using the default window icon.")

    app = PhotoUploadGUI(root)
    root.mainloop()
