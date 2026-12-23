# -*- coding: utf-8 -*-
"""plm_paths_window.py — вынесено из plm_reader.py распилом (см. СПЕКА_РАСПИЛА_PLM_READER.md)."""
# V209 (P1): РАЗРЫВ ЦИКЛА ИМПОРТОВ — имена берём из plm_settings (родной модуль).
import os

from plm_settings import norm_path, save_settings_file


def _split_list(s):
    """Разбор строки «список имён» в список: запятая ИЛИ точка с запятой — разделитель.
    Копия правил из `plm_toolwin.split_list` (импортировать оттуда нельзя — циклический импорт)."""
    return [x.strip() for x in (s or "").replace(";", ",").split(",") if x.strip()]


class PathsWindow:
    """Окно «НАСТРОЙКИ»: папки сканирования, папки-исключения и ГДЕ ЖИВЁТ БАЗА.
    V266 (wave 2, P9): главный путь настроек — вкладка «⚙ Настройки» в plm_toolwin;
    это окно — совместимый шим (старый механизм — требует правки).

    «＋» добавляет строку, «−» удаляет; пустые строки и дубли отбрасываются при сохранении
    (поэтому запятые в именах папок ничему не мешают)."""

    def __init__(self, parent, settings, tk, ttk, filedialog, on_save=None):
        self.tk, self.ttk, self.filedialog = tk, ttk, filedialog
        self.settings = settings
        self.spec = []            # реестр настроек (SETTINGS_SPEC) — нужен и в `save()`
        self.on_save = on_save
        self.win = tk.Toplevel(parent)
        self.win.title("НАСТРОЙКИ")
        self.win.geometry("860x720")
        self.win.transient(parent)
        # V100: содержимое — в canvas с вертикальной прокруткой (настроек стало больше окна)
        self.cv = tk.Canvas(self.win, highlightthickness=0)
        vsb = ttk.Scrollbar(self.win, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.cv.pack(side="left", fill="both", expand=True)

        def _wheel(ev):
            try:
                self.cv.yview_scroll(-1 if ev.delta > 0 else 1, "units")
            except Exception:
                pass

        for _w in (self.cv,):
            _w.bind("<MouseWheel>", _wheel)
        self.rows = {"folders": [], "exclude": [], "db_mirror": [],
                     "service_models": []}
        box = ttk.Frame(self.cv, padding=10)
        self.cv.create_window((0, 0), window=box, anchor="nw")
        box.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        box.bind("<MouseWheel>", _wheel)            # колесо над пустыми зонами фрейма
        ttk.Label(box, text="Папки сканирования (одна строка = один путь):",
                  font=("", 10, "bold")).pack(anchor="w")
        self.sec_scan = self._section(box, "folders")
        # 🔴 28.10.2026 (решение владельца): НАСТРОЙКА «ШАБЛОНЫ» УБРАНА — её заменил `config.pro`.
        # Причина: `config.pro` УЖЕ содержит `start_model_dir` (папка шаблонов) и `template_*`
        # (файлы шаблонов), плюс `pro_library_dir` (библиотека стандартных изделий), форматы,
        # каталог, UDF. Держать «ШАБЛОНЫ» отдельно = дублирование.
        ttk.Label(box, text="CONFIG.PRO Creo — источник шаблонов и библиотек:",
                  font=("", 10, "bold")).pack(anchor="w", pady=(14, 0))
        ttk.Label(box, text="Отсюда берутся: start_model_dir и template_* (шаблоны — родителями связей "
                            "быть не могут), pro_library_dir (библиотека), форматы, каталог, UDF. "
                            "Пусто = настройка выключена (работает ручной список служебных стволов ниже).",
                  foreground="#555", wraplength=760, justify="left").pack(anchor="w")
        cp_line = ttk.Frame(box)
        cp_line.pack(fill="x", pady=(2, 0))
        self.e_cfgpro = ttk.Entry(cp_line)
        self.e_cfgpro.insert(0, str(settings.get("config_pro", "") or ""))
        self.e_cfgpro.pack(side="left", fill="x", expand=True)
        ttk.Button(cp_line, text="Выбрать…", width=10,
                   command=self._pick_cfgpro).pack(side="left", padx=4)
        ttk.Label(box, text="Папки исключений — НЕ читать вовсе (одна строка = один путь):",
                  font=("", 10, "bold")).pack(anchor="w", pady=(14, 0))
        self.sec_exc = self._section(box, "exclude")
        ttk.Label(box, text="ГДЕ ЖИВЁТ БАЗА", font=("", 10, "bold")).pack(anchor="w", pady=(14, 0))
        ttk.Label(box, text="Пусто = рядом с программой, в папке db\\. Можно указать другой диск:",
                  foreground="#555").pack(anchor="w")
        dline = ttk.Frame(box)
        dline.pack(fill="x", pady=(2, 0))
        self.e_db_dir = ttk.Entry(dline)
        self.e_db_dir.insert(0, settings.get("db_dir") or "")
        self.e_db_dir.pack(side="left", fill="x", expand=True)
        ttk.Button(dline, text="Выбрать…", width=10,
                   command=lambda: self._pick(self.e_db_dir)).pack(side="left", padx=4)
        ttk.Label(box, text="Зеркала базы (другая машина/диск): свежая база копируется туда. "
                            "Пусто = не дублировать:",
                  foreground="#555").pack(anchor="w", pady=(8, 0))
        self.sec_mir = self._section(box, "db_mirror")
        ttk.Label(box, text="PURGE — КУДА СКЛАДЫВАТЬ СТАРЫЕ ВЕРСИИ (бэкап, удаления нет):",
                  font=("", 10, "bold")).pack(anchor="w", pady=(14, 0))
        ttk.Label(box, text="Пусто = <чистимая папка>\\_purge_backup\\ГГГГММДД. Можно указать свою — "
                            "например, сетевой архив — старые версии уедут туда:",
                  foreground="#555").pack(anchor="w")
        pline = ttk.Frame(box)
        pline.pack(fill="x", pady=(2, 0))
        self.e_purge_dir = ttk.Entry(pline)
        self.e_purge_dir.insert(0, settings.get("purge_backup_dir") or "")
        self.e_purge_dir.pack(side="left", fill="x", expand=True)
        ttk.Button(pline, text="Выбрать…", width=10,
                   command=lambda: self._pick(self.e_purge_dir)).pack(side="left", padx=4)
        ttk.Label(box, text="Служебные модели — стволы, чьи связи мусорные (шаблоны/библиотеки). "
                            "По одному стволу в строке, можно вручную:",
                  font=("", 10, "bold")).pack(anchor="w", pady=(14, 0))
        self.sec_svc = self._section(box, "service_models", label="＋ ствол")
        mrow = ttk.Frame(box)
        mrow.pack(fill="x", pady=(4, 0))
        ttk.Label(mrow, text="хранить свежих баз в зеркале:").pack(side="left")
        self.sp_mkeep = ttk.Spinbox(mrow, from_=1, to=50, width=4)
        self.sp_mkeep.set(str(settings.get("mirror_keep") or 3))
        self.sp_mkeep.pack(side="left", padx=(4, 14))
        self.var_mfull = tk.BooleanVar(value=bool(settings.get("mirror_full_only", True)))
        ttk.Checkbutton(mrow, text="зеркалить только после ПОЛНОГО скана",
                        variable=self.var_mfull).pack(side="left")
        self.mir_now = ttk.Button(box, text="Скопировать базу в зеркала ПРЯМО СЕЙЧАС",
                                  command=self.copy_now)
        self.mir_now.pack(anchor="w", pady=(6, 0))

        # ═══════ V107: ВСЕ НАСТРОЙКИ — ИЗ ЕДИНОГО РЕЕСТРА (plm_settings.SETTINGS_SPEC) ═══════
        # Владелец: «все настройки должны быть вместе в одном месте и настраиваться; в коде — ошибка».
        # Этот раздел строится АВТОМАТИЧЕСКИ из реестра — тот же список, что и в панели «НАСТРОЙКИ»
        # HTML-страницы. Добавил параметр в реестр → он появился и здесь, и в HTML.
        import plm_settings as _ps
        self.spec = list(_ps.SETTINGS_SPEC)
        ttk.Label(box, text="ПАРАМЕТРЫ (единый список — тот же, что в HTML-кнопке «⚙ НАСТРОЙКИ»):",
                  font=("", 10, "bold")).pack(anchor="w", pady=(16, 0))
        ttk.Label(box, text="Файл настроек: settings\\settings.json. Значения применяются к окну, "
                            "сканированию и HTML-консоли.", foreground="#555").pack(anchor="w")
        self.gvars = {}
        self.gbools = {}
        self.gchoice = {}
        _gbox = ttk.Frame(box)
        _gbox.pack(fill="x", pady=(4, 0))
        _cur_group = None
        _row = 0
        for (grp, key, label, typ, lo, hi) in _ps.SETTINGS_SPEC:
            # 🔴 `special` — настройка с ОТДЕЛЬНЫМ полем (см. `e_cfgpro` выше). В общем цикле
            # НЕ рисуем НИ подписи, НИ поля: иначе в окне ДВА поля одного ключа (баг владельца
            # 28.10.2026: «ещё раз спрашивают конфиг.про!!!»). Пропуск — ДО отрисовки группы,
            # чтобы не создать пустой заголовок.
            if typ == "special":
                continue
            if grp != _cur_group:
                _cur_group = grp
                ttk.Label(_gbox, text=grp, font=("", 9, "bold"),
                          foreground="#2b6cb0").grid(row=_row, column=0, columnspan=2,
                                                     sticky="w", pady=(6, 1))
                _row += 1
            ttk.Label(_gbox, text=label).grid(row=_row, column=0, sticky="w", padx=(10, 8), pady=1)
            if typ == "bool":
                var = tk.BooleanVar(value=bool(settings.get(key, False)))
                ttk.Checkbutton(_gbox, variable=var).grid(row=_row, column=1, sticky="w", pady=1)
                self.gbools[key] = var
            elif typ == "choice":
                var = tk.StringVar(value=str(settings.get(key, (lo or ["auto"])[0])))
                cb = ttk.Combobox(_gbox, textvariable=var, values=list(lo or []),
                                  width=12, state="readonly")
                cb.grid(row=_row, column=1, sticky="w", pady=1)
                self.gchoice[key] = var
            elif typ == "text":
                ent = ttk.Entry(_gbox, width=46)
                ent.insert(0, str(settings.get(key, "") or ""))
                ent.grid(row=_row, column=1, sticky="w", pady=1)
                self.gvars[key] = ent
            elif typ == "list":
                # 🔴 БАГ C эстафеты V137: тип `list` попадал в `else` (числовая крутилка) — ввести
                # список имён было НЕВОЗМОЖНО, а при сохранении `int(float("4орлорпро"))` падал и ключ
                # терялся молча. Здесь — обычная строка через запятую, разбор при сохранении.
                ent = ttk.Entry(_gbox, width=46)
                _lv = settings.get(key, None)
                if isinstance(_lv, str):
                    _lv = [x.strip() for x in _lv.split(",") if x.strip()]
                ent.insert(0, ", ".join(str(x) for x in (_lv or [])))
                ent.grid(row=_row, column=1, sticky="w", pady=1)
                self.gvars[key] = ent
            else:                                   # int
                sp = ttk.Spinbox(_gbox, from_=(lo or 0), to=(hi or 10 ** 9), width=10)
                sp.set(str(settings.get(key, "")))
                sp.grid(row=_row, column=1, sticky="w", pady=1)
                self.gvars[key] = sp
            _row += 1

        foot = ttk.Frame(box)
        foot.pack(fill="x", pady=(12, 0))
        ttk.Button(foot, text="Сохранить", command=self.save).pack(side="left")
        ttk.Button(foot, text="Закрыть", command=self.win.destroy).pack(side="left", padx=6)
        self.msg = ttk.Label(foot, text="", foreground="#555")
        self.msg.pack(side="left", padx=10)
        p_folders = settings.get("folders") or []
        for p in p_folders:
            self.add_row("folders", p)
        for p in (settings.get("exclude") or []):
            self.add_row("exclude", p)
        for p in (settings.get("db_mirror") or []):
            self.add_row("db_mirror", p)
        for m in (settings.get("service_models") or []):
            self.add_row("service_models", m)
        if not self.rows["folders"]:
            self.add_row("folders", "")
        if not self.rows["exclude"]:
            self.add_row("exclude", "")
        if not self.rows["db_mirror"]:
            self.add_row("db_mirror", "")
        if not self.rows["service_models"]:
            self.add_row("service_models", "")

    def _section(self, parent, key, label="＋ папка"):
        fr = self.ttk.Frame(parent)
        fr.pack(fill="x", pady=(4, 0))
        self.ttk.Button(fr, text=label, width=12,
                        command=lambda: self.add_row(key, "")).pack(anchor="w", pady=(0, 2))
        holder = self.ttk.Frame(fr)
        holder.pack(fill="x")
        return holder

    def add_row(self, key, path):
        holder = {"folders": self.sec_scan, "exclude": self.sec_exc,
                  "db_mirror": self.sec_mir,
                  "service_models": self.sec_svc}.get(key, self.sec_scan)
        line = self.ttk.Frame(holder)
        line.pack(fill="x", pady=1)
        ent = self.ttk.Entry(line)
        ent.insert(0, path or "")
        ent.pack(side="left", fill="x", expand=True)
        if key != "service_models":           # служебные стволы — ИМЯ модели, а не папка: без «Выбрать…»
            self.ttk.Button(line, text="Выбрать…", width=10,
                            command=lambda e=ent: self._pick(e)).pack(side="left", padx=4)
        self.ttk.Button(line, text="−", width=3,
                        command=lambda l=line, k=key: self.del_row(k, l)).pack(side="left")
        self.rows[key].append((line, ent))

    def del_row(self, key, line):
        self.rows[key] = [(l, e) for (l, e) in self.rows[key] if l is not line]
        line.destroy()

    def _pick(self, ent):
        d = self.filedialog.askdirectory(initialdir=ent.get() or os.path.expanduser("~"))
        if d:
            ent.delete(0, "end")
            ent.insert(0, d.replace("/", "\\"))

    def _pick_cfgpro(self):
        """ВЫБОР `config.pro` — это ФАЙЛ, а не папка (в отличие от остальных полей)."""
        cur = self.e_cfgpro.get().strip()
        init = os.path.dirname(cur) if (cur and os.path.isfile(cur)) else (
            cur or "Z:\\PTC\\CREO-START")
        f = self.filedialog.askopenfilename(
            title="Выбери config.pro Creo", initialdir=init,
            filetypes=[("config.pro", "config.pro"), ("Все файлы", "*.*")])
        if f:
            self.e_cfgpro.delete(0, "end")
            self.e_cfgpro.insert(0, f.replace("/", "\\"))

    def collect(self):
        """Списки путей: пустые строки и дубли (без учёта регистра) отбрасываются.
        Служебные модели — ИМЕНА стволов (верхний регистр), а не пути."""
        out = {}
        for key in ("folders", "exclude", "db_mirror"):
            seen, vals = set(), []
            for _line, ent in self.rows[key]:
                v = norm_path(ent.get())
                if v and v.lower() not in seen:
                    seen.add(v.lower())
                    vals.append(v)
            out[key] = vals
        seen, vals = set(), []
        for _line, ent in self.rows["service_models"]:
            v = (ent.get() or "").strip().upper()
            if v and v not in seen:
                seen.add(v)
                vals.append(v)
        out["service_models"] = vals
        return out

    def copy_now(self):
        """Прогнать зеркалирование без скана: копия свежей базы — по кнопке."""
        import engine as _e
        self.save()                                  # сначала сохранить пути, что введены
        src = _e.active_db()
        if not os.path.isfile(src):
            self.msg.config(text="нечего копировать: базы ещё нет (нажми Сканировать)")
            return
        try:
            done = _e.mirror_published(src)
        except Exception as ex:
            self.msg.config(text="не удалось: %s" % ex)
            return
        if done:
            self.msg.config(text="скопировано в зеркал: %d (%s)" % (len(done), os.path.basename(src)))
        else:
            self.msg.config(text="зеркала не заданы или совпадают с рабочей папкой")

    def save(self):
        d = self.collect()
        old_dir = (self.settings.get("db_dir") or "").strip()
        # 🔴 28.10.2026: `config.pro` — ЗАМЕНА настройки «ШАБЛОНЫ». Путь ФАЙЛА (не папки).
        # Проверяем существование: указан не тот файл — сообщаем, но НЕ молчим (грабля §83:
        # пустой `except: pass` заставляет настройку «исчезнуть» без объяснения).
        _cp = (self.e_cfgpro.get() or "").strip().strip('"').strip("'").strip()
        _cp = _cp.replace("/", "\\")
        self.settings["config_pro"] = _cp
        # 🔴 БАГ A эстафеты V137 — ПРИЧИНА НАЙДЕНА ПРОБОЙ 28.10.2026:
        # `config_pro` живёт В РЕЕСТРЕ (`SETTINGS_SPEC`, тип `text`), и цикл ниже перезаписывал
        # его значением поля из раздела «ПАРАМЕТРЫ». Если это поле пустое, настройка затиралась
        # в пустоту, хотя в своём поле `e_cfgpro` путь ЕСТЬ. Лечение: поле `e_cfgpro` — ГЛАВНОЕ,
        # пишем его ПОСЛЕ цикла (см. ниже).
        _cp_warn = ""
        if self.settings["config_pro"] and not os.path.isfile(self.settings["config_pro"]):
            _cp_warn = " · ⚠ config.pro НЕ найден: %s" % self.settings["config_pro"]
        self.settings["folders"] = d["folders"]
        self.settings["exclude"] = d["exclude"]
        # 🔴 28.10.2026: НАСТРОЙКА «ШАБЛОНЫ» УБРАНА ПОЛНОСТЬЮ (заменена `config.pro` выше).
        # Здесь её больше НЕ пишем: раньше строка `self.settings["template_folders"] = ...` возвращала
        # мёртвую строку в секцию ПАПОК СКАНИРОВАНИЯ (баг B эстафеты V137).
        self.settings["db_dir"] = norm_path(self.e_db_dir.get())
        self.settings["db_mirror"] = d["db_mirror"]
        self.settings["purge_backup_dir"] = norm_path(self.e_purge_dir.get())   # V99
        self.settings["service_models"] = d["service_models"]
        try:
            self.settings["mirror_keep"] = max(1, min(50, int(self.sp_mkeep.get() or 3)))
        except Exception:
            self.settings["mirror_keep"] = 3
        self.settings["mirror_full_only"] = bool(self.var_mfull.get())
        # V107: ВСЕ настройки из ЕДИНОГО реестра — пишем ровно то, что видно в окне.
        _typ = {k: t for (_g, k, _l, t, _lo, _hi) in self.spec}
        saved_g = 0
        for key, var in getattr(self, "gbools", {}).items():
            self.settings[key] = bool(var.get())
            saved_g += 1
        for key, var in getattr(self, "gchoice", {}).items():
            self.settings[key] = var.get()
            saved_g += 1
        _lst_bad = []
        for key, wdg in getattr(self, "gvars", {}).items():
            try:
                if _typ.get(key) == "list":
                    # 🔴 БАГ C: список имён — строка через запятую; к числу НЕ приводим.
                    _txt = (wdg.get() or "").strip()
                    self.settings[key] = _split_list(_txt)
                elif isinstance(wdg, self.ttk.Entry):      # текст (пути)
                    self.settings[key] = norm_path(wdg.get()) if "dir" in key else wdg.get().strip()
                else:                                      # число
                    self.settings[key] = int(float(str(wdg.get()).replace(",", ".") or 0))
                saved_g += 1
            except Exception as ex:
                # 🔴 грабля §83: НЕ молчать — иначе настройка «исчезает» без объяснения.
                _lst_bad.append("%s (%s)" % (key, ex))
        if _lst_bad:
            self.msg.config(text="НЕ сохранено: " + "; ".join(_lst_bad))
        # 🔴 БАГ A (28.10.2026, «ещё раз спрашивают конфиг.про!!!»): причина была в ДВУХ полях
        # одного ключа — общий реестр SETTINGS_SPEC давал второе поле `config_pro`, и цикл выше
        # затирал путь пустотой. Лечение: ключ помечен типом `special` (отдельное поле `e_cfgpro`,
        # в общий цикл НЕ входит) — строку ниже оставляю как СТРАХОВКУ на случай старых настроек.
        self.settings["config_pro"] = _cp
        save_settings_file(self.settings)
        try:
            import engine as _e
            _e.reset_service_cache()          # папки шаблонов изменились — сбросить кэш служебных
        except Exception:
            pass
        tail = ""
        new_dir = self.settings["db_dir"]
        if new_dir != old_dir:
            # папка базы поменялась — предупреждаем честно: подхватка только при перезапуске окна
            tail = " · база переедет на %s — ПЕРЕЗАПУСТИ окно" % (new_dir or "папку db\\")
        self.msg.config(text="сохранено: папок %d, исключений %d, зеркал %d, "
                             "служебных %d, настроек графа %d%s%s"
                             % (len(d["folders"]), len(d["exclude"]),
                                len(d["db_mirror"]), len(d["service_models"]), saved_g, tail, _cp_warn))
        if self.on_save:
            try:
                self.on_save()
            except Exception:
                pass
