# -*- coding: utf-8 -*-
"""Окно PLM Reader (вынесено из plm_reader.py распилом; см. СПЕКА_РАСПИЛА_PLM_READER.md).

Весь интерфейс: панели, вкладки, деревья, меню, буфер, самопроверка, обновление.
Вызов: plm_reader.main() -> from plm_toolwin import run_gui (ленивый импорт, без цикла).

ВНИМАНИЕ: это ОДНА большая функция run_gui() со ~110 ВЛОЖЕННЫМИ функциями, живущими в общих
локальных (root, tk, ttk, settings, виджеты, _ROWS, _last, cols, shown…). Правки — по якорю
`def <имя>`; рефакторить в класс/миксины — отдельная задача (спека §8).

КАРТА ВЛОЖЕННЫХ ФУНКЦИЙ (порядок = порядок в файле; ищи по `    def <имя>`):
* окно/панель/статус: _lwheel, _paths_text, show_paths, pull_paths, open_paths, limit_changed, _row,
  _auto_changed, stop_scan, _vgrid, _upd_status, _upd_done_dialog + _restart_app (V90: кнопка
  «Перезапустить» после обновления), _apply_update, check_updates_ui, show_facts,
  _copy_status, _status_menu, _wrap_data, _half_sash, _half_try
* Проводник (верх): _e_short, _expl_root_paths, _expl_data, _expl_node, _expl_file_row, _expl_more,
  _expl_fill, fill_explorer, _expl_dbl
* Дерево/таблица/Обзор (верх): debounce, _short, _file_row, node_add, _vals9, _fill_node, _model_values,
  _kind, _resolve, node_add_model, on_open, _dbl_click, fill_tree_view, expand_all, row_uid, make_tree,
  _overview_text + _overview_show + _ov_dbl (Обзор — сводка по всей базе; V88: вкладка ВЕРХНЕГО окна),
  _map_show + _map_data + _squarify + _heat_color + _map_click/_map_motion/_map_open
  (V91/V93: «Карта» — drill-down treemap: папки → модели, клик = открыть/выбрать),
  _river_data + _river_show + _river_release/_river_wheel
  (V95/V96: «Река» — таймлайн правок: авто-шаг д/н/м, только modify, топ-N потоков)
* инструменты ряда: purge_folder, _text_window, purge_show, purge_run, _lout, say, cap, _sel_model,
  where_selected, tree_down, tree_up, changes_selected, open_detail, lt_apply, _fmt, export_bom (состав→CSV)
* НИЖНЕЕ окно (вкладки): _prop_show, _live_vals, _branch_updown, _ltv_model, ltv_open, _plm_data_ref,
  live_auto, _prod_show (Родословная), _links_show + _fill_up + ltv2_open (Связи), _made_window,
  _text_tree_show (Текст), _hist_show (История),
  _graph_data + _graph_layout + _graph_show (Граф — карта на canvas), _bottom_render, _bottom_show (pick=),
  _goto_model + _goto_node (двойной клик = перейти на деталь), _return_to_pick (кнопка «вернуться»),
  _genealogy_open (V87: кнопка «Родословная» → отдельное окно GenealogyWindow),
  _nav_record/_nav_state/_nav_back/_nav_fwd (← → история), _goto_entry (поле «перейти к модели»),
  _roza_show/_roza_draw/_roza_wheel/_roza_zoom/_roza_release (V94: «Роза» — вкладка нижнего окна),
  live_tree, expl_live, tree_live, on_tab
* таблица/сорт/база: sort_key, set_sort, redraw, rebuild_tree, show_readme, check_base, show_check,
  load_base, _active_stamp, refresh_from_db, watch_db, save_settings, save_ui, on_close
* окна истории/скан: split_list, choose_columns, hist_settings, show_history, show_folder_history,
  poll_scan, worker, go, export + _bom_rows/export_bom (состав→CSV), _offer_archive_cleanup
* КОПИРОВАТЬ/ПКМ (в конце файла): _has_native, _foc, _clip_ev, _on_copy, _on_paste, _on_cut, _sel_all,
  _menu_pop, _bind_clip, _bind_clip_all, _clip_ctrl
"""
import os
import re
import json
import math
import datetime
import time
import threading
import queue
import subprocess
CREATE = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # Python\SKILL_python_hidden_run.md §3
import sys
from collections import defaultdict

from plm_reader import (
    APP_TITLE,
    COLS_WIDTH,
    DEFAULT_SETTINGS,
    PathsWindow,
    REPORTS_DIR,
    _WINS,
    _active_db_file,
    _vol_str,
    apply_db_paths,
    archive_dims,
    archive_history,
    copy_source_of,
    db_conn,
    db_facts,
    orphan_models,
    db_rows,
    db_search_rows,
    db_summary,
    db_total,
    dwg_models,
    exclude_list,
    history_folder,
    history_rows,
    history_rows_copy_aware,
    history_window,
    latest_path,
    load_settings_file,
    log_line,
    match_filter,
    norm_path,
    numeric_params,
    outline_mm,
    parse_dt,
    path_under,
    read_bytes,
    read_dims_all,
    read_history,
    real_value,
    roots_of,
    save_csv,
    save_settings_file,
    scan_roots,
    sections,
    tech_notes,
)


class GenealogyWindow:
    """V87: отдельное окно «Родословная изделия» — кнопка «Родословная» над нижним окном.

    Секции (ленивые — данные читаются при раскрытии узла):
      ▲ ОТКУДА ПРИШЛО   — происхождение: заготовка / отливка / копия;
      ▼ СДЕЛАНО ИЗ НЕЁ  — производные (с наименованием / объёмом / rev);
      ▼ ОСНАСТКА (MFG)  — оснастка в прямом составе этой модели;
      ▲ КУДА ВХОДИТ     — все сборки цепочки вверх;
      ⧏ ИСТОРИЯ ФАЙЛОВ  — trail Creo по файлам изделия (правки, ревизии, кто менял).
    Двойной клик по узлу-модели — перейти в неё, «← Назад» — вернуться; на модель ОДНО окно
    (повторный вызов поднимает уже открытое — копий не плодит).
    """

    _open = {}                                  # модель -> её окно (повторный вызов = поднять)
    COLS = ("Тип", "Изделие/файл", "Обозначение", "Наименование", "Кол-во")
    _BASE_KIND = {"наследование": "заготовка", "производная": "отливка",
                  "hash": "заготовка/отливка", "копия": "копия"}
    _EMPTY_INFO = ("", "", "", 0, "", "", 0, 0)

    @classmethod
    def open(cls, parent, model, settings=None, status=None):
        """Открыть окно модели (или поднять уже открытое — одно окно на модель)."""
        win = cls._open.get(model)
        if win is not None:
            try:
                win.deiconify()
                win.lift()
                win.focus_force()
                return None
            except Exception:
                cls._open.pop(model, None)
        return cls(parent, model, settings=settings, status=status)

    def __init__(self, parent, model, settings=None, status=None):
        import tkinter as tk
        from tkinter import ttk
        import engine as eng
        self._tk, self._ttk, self._eng = tk, ttk, eng
        self._settings = settings if isinstance(settings, dict) else None
        self._status_cb = status
        self._models = {}                       # узел дерева -> модель (двойной клик = переход)
        self._lazy = {}                         # узел -> "секция" | "файл" (ленивая загрузка)
        self._files = {}                        # узел файла -> путь файла (для истории)
        self._stack = []                        # «← Назад» — предыдущие модели окна
        self._reg = ""                          # модель, за которой окно зарегистрировано
        self.cur = ""
        self._g_seen = set()                    # посещённые модели (граф) — защита от комбинаторного взрыва
        self._g_max_nodes = 800                 # жёсткий лимит узлов в окне родословной
        self._g_nodes = 0

        win = tk.Toplevel(parent)
        self.win = win
        win.title("Родословная — %s" % model)
        win.geometry("980x620")
        win.minsize(640, 380)
        win.protocol("WM_DELETE_WINDOW", self._close)

        head = ttk.Frame(win, padding=(8, 6))
        head.pack(fill="x")
        self._back = ttk.Button(head, text="← Назад", state="disabled", command=self._go_back)
        self._back.pack(side="left")
        self._hlab = ttk.Label(head, text="", padding=(8, 0))
        self._hlab.pack(side="left")

        box = ttk.Frame(win, padding=6)
        box.pack(fill="both", expand=True)
        tv = ttk.Treeview(box, columns=self.COLS, show="tree headings")
        tv.heading("#0", text="родословная")
        tv.column("#0", width=360, anchor="w")
        for c in self.COLS:
            tv.heading(c, text=c)
            tv.column(c, width=150 if c != "Кол-во" else 70, anchor="w")
        vsb = ttk.Scrollbar(box, orient="vertical", command=tv.yview)
        hsb = ttk.Scrollbar(box, orient="horizontal", command=tv.xview)
        tv.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tv.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        tv.tag_configure("sec", font=("Segoe UI", 9, "bold"))
        tv.tag_configure("inh", foreground="#888")
        self.tv = tv
        tv.bind("<<TreeviewOpen>>", self._on_open)
        tv.bind("<Double-1>", self._on_dbl)

        self._load(model)

    # ---- служебное -------------------------------------------------------
    def _say(self, text):
        if self._status_cb:
            try:
                self._status_cb(text)
            except Exception:
                pass

    def _vals(self, m, info, qty=""):
        """Строка дерева в формате нижнего окна (как _live_vals): (тип, модель, обозначение, наим., кол-во)."""
        role = (info[5] or "") if len(info) > 5 else ""
        kind = "оснастка" if role == "MFG" else ("изделие" if (info[6] or info[7]) else "деталь")
        return (kind, m, info[0] or "", info[1] or "", qty)

    def _register(self, model):
        """Окно привязывается к текущей модели (для «повторный вызов = поднять, не копия»)."""
        for k in [k for k, v in GenealogyWindow._open.items() if v is self.win]:
            GenealogyWindow._open.pop(k, None)
        GenealogyWindow._open[model] = self.win
        self._reg = model

    def _close(self):
        if self._reg and GenealogyWindow._open.get(self._reg) is self.win:
            GenealogyWindow._open.pop(self._reg, None)
        try:
            self.win.destroy()
        except Exception:
            pass

    def _retext(self, node, label):
        try:
            self.tv.item(node, text=label)
        except Exception:
            pass

    def _g_ok(self, model):
        """Предохранитель родословной: модель не посещена и лимит max_nodes=800 не исчерпан."""
        if not model or model in self._g_seen:
            return False
        if self._g_nodes >= self._g_max_nodes:
            return False
        self._g_seen.add(model)
        self._g_nodes += 1
        return True

    # ---- загрузка/навигация ----------------------------------------------
    def _load(self, model, push=True):
        tv = self.tv
        if push and self.cur and self.cur != model:
            self._stack.append(self.cur)
            self._back.state(["!disabled"])
        self.cur = model
        self._models.clear()
        self._lazy.clear()
        self._files.clear()
        tv.delete(*tv.get_children())
        self._register(model)
        info = self._eng.models_info([model]).get(model, self._EMPTY_INFO)
        rn = tv.insert("", "end", open=True, text=model, values=self._vals(model, info))
        self._models[rn] = model
        secs = [("orig", "▲ ОТКУДА ПРИШЛО (происхождение): заготовка / отливка / копия"),
                ("der",  "▼ СДЕЛАНО ИЗ НЕЁ (производные)"),
                ("mfg",  "▼ ОСНАСТКА (MFG) этой модели"),
                ("up",   "▲ КУДА ВХОДИТ (сборки, все уровни)"),
                ("hist", "⧏ ИСТОРИЯ ФАЙЛОВ (правки Creo)")]
        for kind, label in secs:
            sn = tv.insert(rn, "end", text=label, tags=("sec",))
            tv.insert(sn, "end", text="загрузка…")
            self._lazy[sn] = kind
        try:
            tv.yview_moveto(0)
        except Exception:
            pass
        self._hlab.config(text="изделие: %s   (двойной клик — перейти; секции раскрываются сами)" % model)
        self.win.title("Родословная — %s" % model)
        self._say("окно «Родословная»: %s" % model)

    def _go_back(self):
        if self._stack:
            m = self._stack.pop()
            self._load(m, push=False)
            if not self._stack:
                self._back.state(["disabled"])

    def _on_dbl(self, _ev=None):
        """Двойной клик по узлу-модели — перейти в неё (с возвратом «← Назад»)."""
        node = self.tv.focus()
        m = self._models.get(node)
        if m and m != self.cur:
            self._load(m)
            self._back.state(["!disabled"])
        return "break"

    def _on_open(self, _ev=None):
        """Раскрытие узла: ленивая загрузка секции / файла (плейсхолдер «загрузка…» = не читали)."""
        node = self.tv.focus()
        kind = self._lazy.get(node)
        if not kind:
            return
        kids = self.tv.get_children(node)
        if not kids or self.tv.item(kids[0], "text") != "загрузка…":
            return
        self.tv.delete(*kids)
        try:
            {"orig": self._sec_orig, "der": self._sec_der, "mfg": self._sec_mfg,
             "up": self._sec_up, "hist": self._sec_hist, "file": self._sec_file}[kind](node)
        except Exception as ex:
            self.tv.insert(node, "end", text="ошибка: %s" % ex)
        finally:
            self._lazy.pop(node, None)


    # ---- секции -----------------------------------------------------------
    def _sec_orig(self, node):
        """▲ ОТКУДА ПРИШЛО: заготовки/отливки + «модель скопирована от …» (из самой модели)."""
        bases = self._eng.derived_bases(self.cur)
        info = self._eng.models_info([b for b, _ in bases if b])
        for b, k in bases:
            kd = GenealogyWindow._BASE_KIND.get(k, k or "источник")
            if not b:
                self.tv.insert(node, "end", text="◄ %s: имя не найдено (в файле только код)" % kd)
                continue
            if not self._g_ok(b):
                continue
            n = self.tv.insert(node, "end", text="◄ %s: %s" % (kd, b),
                               values=self._vals(b, info.get(b, self._EMPTY_INFO)))
            self._models[n] = b
        if not bases:
            self.tv.insert(node, "end", text="— происхождения в базе нет")
        self._retext(node, "▲ ОТКУДА ПРИШЛО (происхождение): %d" % len(bases))

    def _sec_der(self, node):
        """▼ СДЕЛАНО ИЗ НЕЁ: производные/отражения с наименованием, объёмом и rev."""
        rows = self._eng.made_of_list(self.cur, 500)
        info = self._eng.models_info([r[0] for r in rows if r[0]])
        for nm, kind, _name, vol, rev in rows:
            kd = GenealogyWindow._BASE_KIND.get(kind, kind or "производная")
            note = " ".join(x for x in (("%.0f мм³" % vol) if vol else "",
                                        ("rev%s" % rev) if rev else "") if x)
            if not self._g_ok(nm):
                continue
            n = self.tv.insert(node, "end", text="▼ %s: %s" % (kd, nm),
                               values=self._vals(nm, info.get(nm, self._EMPTY_INFO), note))
            self._models[n] = nm
        if not rows:
            self.tv.insert(node, "end", text="— из неё ничего не сделано")
        self._retext(node, "▼ СДЕЛАНО ИЗ НЕЁ (производные): %d" % len(rows))

    def _sec_mfg(self, node):
        """▼ ОСНАСТКА (MFG): позиции прямого состава с ролью MFG."""
        kids = self._eng.plm_children(self.cur)
        info = self._eng.models_info([c for c, _ in kids])
        n_mfg = 0
        for c, q in kids:
            i = info.get(c, self._EMPTY_INFO)
            if (i[5] or "") != "MFG":
                continue
            if not self._g_ok(c):
                continue
            n_mfg += 1
            n = self.tv.insert(node, "end", text="◆ оснастка: %s  x%d" % (c, q),
                               values=self._vals(c, i, "x%d" % q))
            self._models[n] = c
        if not n_mfg:
            self.tv.insert(node, "end", text="— оснастки (MFG) в прямом составе нет")
        self._retext(node, "▼ ОСНАСТКА (MFG): %d" % n_mfg)

    def _sec_up(self, node):
        """▲ КУДА ВХОДИТ: все сборки цепочки вверх (все уровни), уникальные."""
        up = self._eng.plm_up_data(self.cur, 8)
        chain = {}
        for _ch, lst in up.items():
            for par, qty in lst:
                chain.setdefault(par, qty or 1)
        chain.pop(self._eng.stem(self.cur), None)
        info = self._eng.models_info(list(chain))
        for p in sorted(chain):
            if not self._g_ok(p):
                continue
            n = self.tv.insert(node, "end", text="▲ %s  x%d" % (p, chain[p]),
                               values=self._vals(p, info.get(p, self._EMPTY_INFO), "x%d" % chain[p]))
            self._models[n] = p
        if not chain:
            self.tv.insert(node, "end", text="— в сборки не входит (верхняя позиция)")
        self._retext(node, "▲ КУДА ВХОДИТ (сборки): %d" % len(chain))

    def _sec_hist(self, node):
        """⧏ ИСТОРИЯ: список файлов изделия (trail читается при раскрытии файла)."""
        try:
            con = self._eng.connect()
            paths = [r[0] for r in con.execute("SELECT path FROM snapshots WHERE model=? ORDER BY path",
                                                (self._eng.stem(self.cur),))]
            con.close()
        except Exception:
            paths = []
        for p in paths:
            n = self.tv.insert(node, "end", text="файл: %s" % os.path.basename(p),
                               values=("история", os.path.basename(p), "", "", ""))
            self.tv.insert(n, "end", text="загрузка…")
            self._lazy[n] = "file"
            self._files[n] = p
        if not paths:
            self.tv.insert(node, "end", text="— файлов изделия в базе нет")
        self._retext(node, "⧏ ИСТОРИЯ ФАЙЛОВ: файлов %d" % len(paths))

    def _sec_file(self, node):
        """Правки одного файла: trail Creo через history_rows (как вкладка «История файла»)."""
        p = self._files.get(node)
        if not p:
            self.tv.insert(node, "end", text="— путь файла потерян")
            return
        if self._settings is None:
            try:
                self._settings = load_settings_file()
            except Exception:
                self._settings = {}
        rows = history_rows(p, self._settings) or []
        for row in rows:
            self.tv.insert(node, "end", text="%s  rev%s  %s" % (
                               row.get("Дата", ""), row.get("Ревизия", ""), row.get("Пользователь", "")),
                           values=("правка", os.path.basename(p), row.get("Ревизия", ""),
                                   row.get("Пользователь", ""), row.get("Что изменено", "") or ""),
                           tags=("inh",))
        if not rows:
            self.tv.insert(node, "end", text="— следов правок (trail) в файле нет")
        self._retext(node, "⧏ %s: записей %d" % (os.path.basename(p), len(rows)))



_MAP_TIP_HINT = "наведи курсор на блок — покажу папку/модель и дату последней правки"


def river_share_pct(top_sum, rows):
    """V212: доля правок топ-N среди ВСЕХ правок журнала («Река»), в процентах — ДРОБНО.

    Зачем: прежний показ `int(100.0 * top_sum / rows)` на боевой базе давал ровно «0%»
    (замер 17.11.2026: топ-10 = 215 событий из 72241 = 0.30%) — правки «размазаны» по
    десяткам тысяч моделей, и целочисленное усечение ВРАЛО владельцу. Возвращаем float,
    показ форматирует одну цифру после запятой (см. `_river_show`).
    """
    return (100.0 * top_sum / rows) if rows else 0.0


def graph_point(xi, lv, vert, nw, nh, step):
    """V213: (x-индекс раскладки, уровень) -> пиксели (px, py) для нижнего «Графа».

    vert=True — уровни СВЕРХУ ВНИЗ (строй «col», так окно рисовало всегда);
    vert=False — уровни СЛЕВА НАПРАВО (строй «row», настройка `graph_graph_layout`).
    """
    if vert:
        return xi * (nw + 12), lv * step
    # 🔴 V217-C: шаг уровней по X расширен `nw + 48` → `nw + 95` — подписи рёбер
    # (`x28`, `x16`) не наезжают на соседнюю колонку карточек.
    return lv * (nw + 95), xi * step


def graph_out(dx, vert, nw, nh):
    """V213: смещение точки выхода ребра «к соседнему уровню» (dx=+1 — ниже/правее)."""
    if vert:
        return 0, dx * (nh // 2)
    return dx * (nw // 2), 0


def graph_ranks(pos):
    """V216: ЛОКАЛЬНЫЙ ранг узла ВНУТРИ его уровня для компактной раскладки нижнего «Графа».

    Зачем: ось «внутри уровня» раньше несла ГЛОБАЛЬНЫЙ индекс раскладки `xi` (счётчик листьев
    всего дерева) — узлы одного уровня разлетались по оси на тысячи пикселей, а уровни стояли
    вплотную ⇒ карта сжималась в узкую вертикальную линию. Здесь каждому узлу даём ранг 0,1,2…
    внутри своего уровня (порядок сохраняем по исходному `xi` — топология ветвей не рвётся).

    `pos` = {узел: (xi, level)} → {узел: rank}. Тестируется отдельно (tests/test_graph_geometry).
    """
    by_lvl = {}
    for n, (xi, lv) in pos.items():
        by_lvl.setdefault(int(round(float(lv))), []).append((xi, n))
    rank = {}
    for _lv, lst in by_lvl.items():
        for i, (_xi, n) in enumerate(sorted(lst)):
            rank[n] = i
    return rank


def parse_change_date(s):
    """V213: дата из `changes.ts` — ISO («2026-11-17 10:33:41») ИЛИ легаси «дд.мм.гггг»; иначе None.

    Зачем: легаси-вид журнала хранит `ts` как «31.07.2023 …», и прежний парсер (%Y-%m-%d)
    молча возвращал None — такие записи выпадали из «Реки».
    """
    t = (s or "").strip()[:10]
    for _fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.datetime.strptime(t, _fmt).date()
        except Exception:
            pass
    return None


def _api_ui_tick(root, interval=5000):
    """V221: периодически обновлять вкладку «API» (журнал) — пока окно живо."""
    try:
        _fn = getattr(_API_GLOBAL, 'ui_refresh', None)
        if _fn:
            _fn()
    except Exception:
        pass
    try:
        root.after(interval, lambda: _api_ui_tick(root, interval))
    except Exception:
        pass


class _ApiGlobal:
    """Держатель API-сервера (чтобы переменная не терялась в run_gui)."""
    server = None
    ui_refresh = None


_API_GLOBAL = _ApiGlobal()


def run_gui():
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    settings = load_settings_file()                     # битый/чужой файл не роняет окно
    import engine as _eng_start                      # движок нужен ДО первого чтения базы
    _db_dir, _db_mirrors = apply_db_paths(settings, _eng_start)   # база может жить на другом диске
    if settings.get("db_dir") or settings.get("db_mirror"):
        log_line("база: папка %s · зеркал: %s"
                 % (_db_dir, ", ".join(_db_mirrors) if _db_mirrors else "нет"))
    _cols = settings.get("columns")                     # новые колонки дат — и для старых настроек
    if isinstance(_cols, list):
        _off = 0
        for _c in ("Создан", "Изменён"):
            if _c not in _cols:
                _i = (_cols.index("Дата") + 1 + _off) if "Дата" in _cols else len(_cols)
                _cols.insert(_i, _c)
                _off += 1

    root = tk.Tk()
    root.title(APP_TITLE)
    root.geometry("1520x900")         # 07.10.2026: настройки СЛЕВА + основное поле пополам
    root.minsize(980, 620)            # панель слева + два окна видно и в небольшом окне

    # 07.10.2026: НАСТРОЙКИ И КНОПКИ — В ЛЕВОЙ КОЛОНКЕ (узкая колонка ПРОКРУЧИВАЕТСЯ,
    # поэтому настройки не «срываются» за край при коротком окне)
    lhost = ttk.Frame(root, width=330)
    lhost.pack_propagate(False)            # колонка держит свою ширину
    lcanv = tk.Canvas(lhost, width=312, bg="#f8f9fa", highlightthickness=0)
    lsb = ttk.Scrollbar(lhost, orient="vertical", command=lcanv.yview)
    lcanv.configure(yscrollcommand=lsb.set)
    lsb.pack(side="right", fill="y")
    lcanv.pack(side="left", fill="both", expand=True)

    def _lwheel(ev):
        try:
            lcanv.yview_scroll(int(-1 * (ev.delta / 120)), "units")
        except Exception:
            pass

    top = ttk.Frame(lcanv, padding=2)      # панель настроек живёт В КАНВЕ (прокрутка колесом)
    lcanv.create_window((0, 0), window=top, anchor="nw")
    top.bind("<Configure>", lambda e: lcanv.configure(scrollregion=lcanv.bbox("all")))
    for _lw in (lcanv, top):
        _lw.bind("<MouseWheel>", _lwheel)
    row1 = ttk.Frame(top)                  # группы 1 (СВЕРХУ ВНИЗ): ПАПКИ · СКАН · ПОКАЗ
    row1.pack(fill="x")
    row2 = ttk.Frame(top)                  # группы 2: Purge · СКАНИРОВАНИЕ · ИНСТРУМЕНТЫ
    row2.pack(fill="x")
    grp_paths = ttk.LabelFrame(row1, text=" ПАПКИ ", padding=8)
    grp_paths.pack(fill="x", pady=(0, 6))
    grp_scan = ttk.LabelFrame(row1, text=" СКАН ", padding=8)
    grp_scan.pack(fill="x", pady=(0, 6))
    grp_show = ttk.LabelFrame(row1, text=" ПОКАЗ ", padding=8)
    grp_show.pack(fill="x", pady=(0, 6))
    grp_purge = ttk.LabelFrame(row2, text=" Purge — старые версии в бэкап, удаления нет ", padding=8)
    grp_purge.pack(fill="x", pady=(0, 6))
    grp_do = ttk.LabelFrame(row2, text=" СКАНИРОВАНИЕ ", padding=8)
    grp_do.pack(fill="x", pady=(0, 6))
    grp_tools = ttk.LabelFrame(row2, text=" ИНСТРУМЕНТЫ ", padding=8)
    grp_tools.pack(fill="x", pady=(0, 6))
    spath = grp_paths                      # панель путей живёт в группе «ПАПКИ»
    _hidden = ttk.Frame(top)               # невидимый держатель (совместимость разметки)
    class _Field:
        """Поле-путь БЕЗ виджета: ввод путей живёт в окне «⚙ НАСТРОЙКИ…», тут только значение."""

        def __init__(self, value=""):
            self.v = value or ""

        def get(self):
            return self.v

        def delete(self, *_a):
            self.v = ""

        def insert(self, _i, val):
            self.v = str(val)

    _flds = settings.get("folders") or []
    e_folder = _Field(_flds[0] if len(_flds) > 0 else "")
    e_folder2 = _Field(_flds[1] if len(_flds) > 1 else "")

    def _paths_text(items, max_chars=64):
        """Все пути СЛИТНО через запятую; если длинно — обрезка с «…» (не больше 2 строк)."""
        if not items:
            return "—"
        joined = ", ".join(items)
        if len(joined) > max_chars:
            return joined[:max_chars - 1] + "…"
        return joined

    def show_paths():
        """Что настроено: папки скана и исключения — слитно через запятую, максимум в 2 строки."""
        flds = scan_roots(e_folder.get(), e_folder2.get(), settings.get("folders"))
        exc = exclude_list(settings.get("exclude"))
        lbl_p.config(text="Папок скана: %d. %s" % (len(flds), _paths_text(flds)))
        lbl_e.config(text="Исключено: %d. %s" % (len(exc), _paths_text(exc)))

    def pull_paths():
        """После окна «⚙ НАСТРОЙКИ…»: значения — в поля-держатели, подписи — на панель."""
        flds = settings.get("folders") or []
        e_folder.v = flds[0] if flds else ""
        e_folder2.v = flds[1] if len(flds) > 1 else ""
        show_paths()

    def open_paths():
        # V266 (wave 2, P9): настройки живут во вкладке «⚙ Настройки» — кнопка ведёт туда
        # и раскрывает группу ПУТИ. PathsWindow остаётся совместимым шимом (старый механизм).
        try:
            nb.select(tab_settings)
            _sgonly("ПУТИ")
        except Exception:
            PathsWindow(root, settings, tk, ttk, filedialog, on_save=pull_paths)

    btn_paths = ttk.Button(spath, text="⚙ НАСТРОЙКИ…", command=open_paths, width=26)
    btn_paths.grid(row=0, column=0, sticky="w")
    lim = ttk.Frame(grp_show)
    lim.pack(fill="x")
    ttk.Label(lim, text="строк в таблице и в фильтре:").pack(side="left")
    sp_limit = ttk.Spinbox(lim, from_=1000, to=1000000, increment=5000, width=9)
    sp_limit.set(int(settings.get("show_limit") or 50000))
    sp_limit.pack(side="left", padx=4)
    ttk.Label(grp_show, text="(столько же строк отдаёт поиск по фильтру)", foreground="#666").pack(anchor="w")

    def limit_changed(*_):
        try:
            settings["show_limit"] = max(1000, min(1000000, int(sp_limit.get() or 50000)))
            save_settings()
        except Exception:
            pass

    sp_limit.bind("<FocusOut>", limit_changed)
    sp_limit.bind("<Return>", limit_changed)
    lbl_p = ttk.Label(spath, text="", foreground="#666", justify="left", wraplength=282)
    lbl_p.grid(row=1, column=0, sticky="w", pady=(4, 0))
    lbl_e = ttk.Label(spath, text="", foreground="#666", justify="left", wraplength=282)
    lbl_e.grid(row=2, column=0, sticky="w")
    show_paths()

    def _row(parent, label, width=5):
        """Строка «подпись + поле» внутри группы."""
        f = ttk.Frame(parent)
        f.pack(fill="x", pady=1)
        ttk.Label(f, text=label).pack(side="left")
        e = ttk.Entry(f, width=width)
        e.pack(side="left", padx=4)
        return e

    e_depth = _row(grp_scan, "Глубина папок (0 = все):", 5)
    e_depth.delete(0, "end")
    e_depth.insert(0, str(settings.get("depth", 0)))
    e_max = _row(grp_scan, "Пропускать файлы > МБ:", 5)
    e_max.delete(0, "end")
    e_max.insert(0, str(settings.get("max_size_mb", 24)))
    var_rec = tk.BooleanVar(value=settings.get("recurse", True))
    ttk.Checkbutton(grp_scan, text="с подпапками", variable=var_rec).pack(anchor="w")
    var_lat = tk.BooleanVar(value=settings.get("latest_only", True))
    ttk.Checkbutton(grp_scan, text="только последние версии", variable=var_lat).pack(anchor="w")

    e_keep = _row(grp_purge, "оставить версий:", 4)
    e_keep.delete(0, "end")
    e_keep.insert(0, str(settings.get("purge_keep", 2)))
    ttk.Label(grp_purge, text="ПЛАН — что уйдёт; «в бэкап» — перенести",
              foreground="#666").pack(anchor="w", pady=(2, 3))
    b_purge_plan = ttk.Button(grp_purge, text="Purge: ПЛАН", width=20,
                              command=lambda: purge_show())
    b_purge_plan.pack(anchor="w", pady=1)
    b_purge_run = ttk.Button(grp_purge, text="Purge: в бэкап…", width=20,
                             command=lambda: purge_run())
    b_purge_run.pack(anchor="w", pady=1)
    b_purge_rb = ttk.Button(grp_purge, text="Purge: откатить…", width=20,
                            command=lambda: purge_rollback())
    b_purge_rb.pack(anchor="w", pady=1)

    def _auto_changed():
        try:
            settings["auto_refresh"] = bool(var_auto.get())
            save_settings()
        except Exception:
            pass

    var_auto = tk.BooleanVar(value=settings.get("auto_refresh", True))
    ttk.Checkbutton(grp_show, text="автообновление", variable=var_auto,
                    command=_auto_changed).pack(anchor="w", pady=(4, 0))

    def sync_left():
        """V266 (P9): единый источник правды — `settings`. Вкладка «⚙ Настройки»
        после сохранения обновляет этим левые дубли (e_depth/e_max/e_keep/sp_limit/галки)."""
        try:
            e_depth.delete(0, "end")
            e_depth.insert(0, str(settings.get("depth", 0)))
            e_max.delete(0, "end")
            e_max.insert(0, str(settings.get("max_size_mb", 8)))
            e_keep.delete(0, "end")
            e_keep.insert(0, str(settings.get("purge_keep", 2)))
            sp_limit.set(str(settings.get("show_limit", 50000)))
            var_rec.set(bool(settings.get("recurse", True)))
            var_lat.set(bool(settings.get("latest_only", True)))
            var_auto.set(bool(settings.get("auto_refresh", True)))
        except Exception as e:
            log_line("sync_left: не обновлены левые дубли (%s)" % e)
    # 🔴🔴 V161 (владелец: «кнопка должна только запускать скан, а как читать/перечитывать —
    # это настройки, не кнопка»). БЫЛО: галочка «перечитать всё» (`var_full`) стояла в панели
    # ПОКАЗА и ЧИТАЛАСЬ кнопкой «Сканировать» ПРИ КАЖДОМ нажатии. Оставленная нажатой, она
    # превращала КАЖДЫЙ обычный скан в полный пересчёт: кэш `размер+время` отключён
    # (`engine.do_scan`: `if not full and ...`), перечитывались ВСЕ 60 000 файлов,
    # перезаписывались все таблицы — отсюда и рост базы, и минуты на прогон.
    # СТАЛО: галочки НЕТ. Есть РАЗОВАЯ кнопка «Перечитать всё» — сбрасывается сама после
    # запуска. Обычная кнопка «Сканировать» ВСЕГДА читает только изменённое (кэш работает).
    var_full = tk.BooleanVar(value=False)           # всегда False — режим задаёт кнопка, не галочка

    btn = ttk.Button(grp_do, text="Сканировать", width=18)
    btn.pack(anchor="w", pady=1)

    def stop_scan():
        root._plm_stop = True
        lbl.config(text="останавливаю…")

    # 🔴 V161: РАЗОВЫЙ полный скан — ОТДЕЛЬНАЯ кнопка (не галочка!). После нажатия
    # `var_full` сбрасывается в False в `go()`, поэтому следующий обычный скан снова
    # использует кэш. Случайно «оставить включённым» больше НЕЛЬЗЯ.
    b_refull = ttk.Button(grp_do, text="Перечитать всё", width=18,
                          command=lambda: go(full=True))
    b_refull.pack(anchor="w", pady=1)

    b_stop = ttk.Button(grp_do, text="Стоп", command=stop_scan, state="disabled", width=18)
    b_stop.pack(anchor="w", pady=1)
    b_check = ttk.Button(grp_do, text="Актуально?", width=18, command=lambda: check_base())
    b_check.pack(anchor="w", pady=1)
    # V159: «Снять замок» — когда прошлый скан упал/закрыт крестиком, замок держит машину
    # до LOCK_STALE_SEC и владелец видит «идёт скан на <машина>» на СВОЁМ же зависшем скане.
    b_unlock = ttk.Button(grp_do, text="Снять замок", width=18, command=lambda: unlock_base())
    b_unlock.pack(anchor="w", pady=1)

    def _vgrid(parent, items, per_col=4, width=18):
        """Кнопки ВЕРТИКАЛЬНО: не больше per_col в столбик, дальше — следующий столбец правее.
        per_col=4 при 7 кнопках даёт РОВНО 2 столбца = 2 инструмента В СТРОКУ — влезает в узкую панель."""
        for i, (text, cmd) in enumerate(items):
            col, row = divmod(i, per_col)
            padx = (0 if col == 0 else 8, 0)
            if isinstance(cmd, (list, tuple)):          # V214: кнопка-МЕНЮ (напр. «Дополнительно»)
                mb = ttk.Menubutton(parent, text=text, width=width)
                menu = tk.Menu(mb, tearoff=0)
                for lbl_txt, lbl_fn in cmd:
                    menu.add_command(label=lbl_txt, command=lbl_fn)
                mb["menu"] = menu
                mb.grid(row=row, column=col, sticky="ew", padx=padx, pady=1)
            else:
                ttk.Button(parent, text=text, width=width, command=cmd).grid(
                    row=row, column=col, sticky="ew", padx=padx, pady=1)
    def show_manifest():
        """Явная карточка манифеста version.json (V228, 09.12.2026)."""
        try:
            import json as _json
            p = os.path.join(eng.HERE, "version.json")
            d = _json.loads(open(p, encoding="utf-8-sig").read())
            files = d.get("files") or {}
            messagebox.showinfo(
                "Манифест version.json",
                "Файл: %s\nВерсия: %s · schema: %s\nФайлов в манифесте: %d\n\n"
                "Если менялись engine.py / plm_api_adapter.py — пересоберите манифест:\n"
                "  python make_version_json.py \"...\"\n"
                "  python make_version_json.py --verify\n"
                "Иначе Z/Гит обновление покажет SHA-256 mismatch."
                % (p, d.get("version"), d.get("schema_version"), len(files)))
        except Exception as e:
            messagebox.showwarning("Манифест version.json", "Не прочитан: %s" % e)

    _vgrid(grp_tools, [
        ("История выбранного", lambda: show_history()),
        ("История по папке", lambda: show_folder_history()),
        ("Столбцы и параметры…", lambda: choose_columns()),
        # V127: здоровье файлов Creo (регенерация) — владелец: «нужно знать здоровье файлов».
        ("Здоровье файлов", lambda: show_health()),
        ("Выгрузить в CSV", lambda: export()),
        ("README", lambda: show_readme()),
        ("Проверить обновление", lambda: check_updates_ui(True)),
        ("Манифест version.json", show_manifest),
        # V214: «Дополнительно» — теперь МЕНЮ. Технический «Аудит / БД…» убран из основного
        # блока «ИНСТРУМЕНТЫ» (обычному инженеру он не нужен) и спрятан сюда — для администратора.
        ("Дополнительно", [("Интересные факты по базе", lambda: show_facts()),
                           ("Сервис базы данных (для администратора)…", lambda: _open_db_admin())]),
        ("Состав в CSV", lambda: export_bom()),   # V83: BOM текущего изделия нижнего окна
        ("Лог", lambda: show_log()),              # V159: открыть engine.log (владелец: «лога нет»)
    ], per_col=5)   # V214: 10 кнопок = 5+5 = ДВА столбца («Аудит / БД…» перенесена в меню)
    def _upd_status(text):
        try:
            root.after(0, lambda: lbl.config(text=text))
        except Exception:
            pass

    def _restart_app():
        """V90: «Перезапустить» — новая копия процесса (тот же python + тот же скрипт), текущая уходит."""
        try:
            script = os.path.abspath(sys.argv[0])
            subprocess.Popen([sys.executable, script] + list(sys.argv[1:]),
                             cwd=os.path.dirname(script) or None, creationflags=CREATE)
            os._exit(0)                  # дочерняя копия уже запущена — фоновые потоки не ждём
        except Exception as e:           # не вышло — сказать и оставить ручной перезапуск
            try:
                messagebox.showwarning("Перезапуск",
                                       "Не удалось перезапустить: %s.\nПерезапустите вручную." % e)
            except Exception:
                pass

    def _upd_done_dialog(remote, n_files, n_obsolete, note, migrated=None, removed=None):
        """V90: итог обновления — НЕ messagebox (там только «ОК»), а окно с кнопкой «Перезапустить»."""
        win = tk.Toplevel(root)
        win.title("Обновление")
        win.transient(root)
        _extra = ""
        if removed:
            _extra += "\nУстаревших файлов удалено: %d (%s)" % (
                len(removed), ", ".join(removed[:6]))
        if isinstance(migrated, dict) and migrated.get("to") is not None:
            _extra += "\nСхема базы: %s → %s (данные целы)" % (migrated.get("from"), migrated.get("to"))
        elif isinstance(migrated, dict) and migrated.get("error"):
            _extra += "\n⚠️ Схема базы НЕ обновлена: %s" % migrated.get("error")
        ttk.Label(win, padding=(12, 10), justify="left", anchor="w",
                  text=("Обновлено до %s.\nФайлов: %d, устаревших убрано: %d.%s%s\n\n"
                        "Перезапустите программу — или нажмите «Перезапустить»."
                        % (remote, n_files, n_obsolete, _extra, note))).pack(fill="both", expand=True)
        bf = ttk.Frame(win, padding=(12, 0, 12, 10))
        bf.pack(fill="x")
        ttk.Button(bf, text="Перезапустить", command=_restart_app).pack(side="right")
        ttk.Button(bf, text="ОК", command=win.destroy).pack(side="right", padx=(0, 6))
        win.transient(root)

        def _place_center(_again=False):
            """V93: строго по центру ГЛАВНОГО окна; повтор после показа — размер уже измерен."""
            try:
                win.update_idletasks()
                rw, rh = root.winfo_width(), root.winfo_height()
                ww, wh = win.winfo_width(), win.winfo_height()
                if rw < 100 or rh < 100 or ww < 40 or wh < 40:
                    x = (win.winfo_screenwidth() - max(ww, 360)) // 2
                    y = (win.winfo_screenheight() - max(wh, 160)) // 2
                else:
                    x = root.winfo_rootx() + (rw - ww) // 2
                    y = root.winfo_rooty() + (rh - wh) // 2
                win.geometry("+%d+%d" % (max(0, x), max(0, y)))
                if _again:
                    win.attributes("-topmost", True)
                    win.attributes("-topmost", False)
            except Exception:
                pass

        _place_center()
        win.after(80, lambda: _place_center(True))

    def _apply_update(files, remote, remove=None, schema_version=None):
        def work():
            _upd_status("обновление: качаю файлы…")
            # 🔴 V160: передаём СХЕМУ БД и СПИСОК УСТАРЕВШИХ — обновление бесшовно
            # (миграция базы + удаление ненужных файлов, накопленных за 5–20 версий).
            res = eng.sync_by_manifest(files, remove=remove, schema_version=schema_version)
            if res.get("ok"):
                warns = res.get("warnings") or []
                note = ("\n\nПримечание: у части файлов SHA не совпал с манифестом (манифест "
                        "отстал от кода) — они всё равно установлены: %s. Это не ошибка."
                        % ", ".join(warns)) if warns else ""
                # V109: страница PDM-Консоли НЕ хранится в git (собирается на месте) — после
                # обновления пересобираем её САМИ, иначе остаётся старая (без превью и истории),
                # и владелец видит «нет картинок». Сбои пересборки НЕ ломают обновление.
                if res.get("graph_rebuild"):
                    try:
                        _upd_status("обновление: пересобираю страницу PDM-Консоли…")
                        import plm_graph
                        # main() читает ключ `--no-open` из sys.argv (страницу только пересобрать)
                        argv0 = list(sys.argv)
                        if "--no-open" not in sys.argv:
                            sys.argv.append("--no-open")
                        try:
                            plm_graph.main()
                        finally:
                            sys.argv[:] = argv0
                        eng.log("update: страница PDM-Консоли пересобрана после обновления")
                    except Exception as e:               # noqa: BLE001
                        eng.log("update: страницу пересобрать не удалось: %s" % e)
                _upd_status("обновлено до %s — перезапустите программу" % remote)
                root.after(0, lambda: _upd_done_dialog(
                    remote, len(res.get("updated", [])), len(res.get("obsolete", [])),
                    note, res.get("migrated"), res.get("removed")))
            else:
                _upd_status("обновление не удалось: %s" % res.get("error"))
                root.after(0, lambda: messagebox.showwarning(
                    "Обновление", "Не удалось: %s" % res.get("error")))
        threading.Thread(target=work, daemon=True).start()

    def check_updates_ui(manual=False):
        def work():
            _upd_status("проверяю обновления…")
            r = eng.check_updates()
            if not r.get("ok"):
                _upd_status("проверка обновлений: %s" % r.get("error"))
                if manual:
                    root.after(0, lambda: messagebox.showwarning(
                        "Обновление", "Не удалось проверить: %s" % r.get("error")))
                return
            if r.get("available"):
                _upd_status("есть обновление: %s" % r.get("remote"))
                msg = ("Доступна версия %s (у вас %s).\n\n%s\n\nОбновить сейчас?"
                       % (r.get("remote"), r.get("local"), r.get("notes") or ""))
                def ask():
                    if messagebox.askyesno("Есть обновление", msg):
                        # 🔴 V160: передаём СХЕМУ БД и список УСТАРЕВШИХ → бесшовно через 5–20 версий
                        _apply_update(r.get("files") or {}, r.get("remote"),
                                      r.get("remove") or [], r.get("schema_version"))
                root.after(0, ask)
            else:
                _upd_status("обновлений нет (версия %s)" % r.get("local"))
                if manual:
                    root.after(0, lambda: messagebox.showinfo(
                        "Обновление", "У вас последняя версия: %s" % r.get("local")))
        threading.Thread(target=work, daemon=True).start()

    def show_health():
        """V127: ЗДОРОВЬЕ ФАЙЛОВ — какие модели требуют регенерации (без запуска Creo).

        Владелец: «Нужно знать историю и ЗДОРОВЬЕ файлов крео». Creo пишет в файл `reg_status`
        (0 = регенерирована, иное = требует регенерации) и наличие неактивной геометрии.
        """
        win = tk.Toplevel(root)
        win.title("PLM Reader — здоровье файлов (регенерация)")
        win.geometry("720x520")
        win.transient(root)
        head = ttk.Label(win, text="считаю…", padding=8)
        head.pack(anchor="w")
        tv = ttk.Treeview(win, columns=("m", "r", "i"), show="headings", height=20)
        for c, t, w in (("m", "Модель", 340), ("r", "Регенерация", 190), ("i", "неактивной геометрии", 150)):
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="w")
        tv.pack(fill="both", expand=True, padx=8, pady=4)

        def work():
            try:
                bad = eng.bad_health()
                allh = eng.health_summary() if hasattr(eng, "health_summary") else {}
            except Exception as e:      # noqa: BLE001
                bad, allh = [], {"error": str(e)}

            def done():
                try:
                    tv.delete(*tv.get_children())
                    for m, r, i in bad:
                        tv.insert("", "end", values=(m, r, i))
                    txt = "требуют регенерации: %d" % len(bad)
                    if allh.get("total"):
                        txt += "  ·  всего проверено: %d  ·  здоровых: %d" % (
                            allh["total"], allh.get("ok", 0))
                    head.config(text=txt)
                except Exception:
                    pass
            root.after(0, done)
        threading.Thread(target=work, daemon=True).start()
        ttk.Button(win, text="Пересчитать",
                   command=lambda: threading.Thread(target=work, daemon=True).start()).pack(pady=6)

    def show_log():
        """🔴 V159 (03.11.2026): ОКНО ЛОГА. Владелец: «а лога то и нет. Как лог то открыть?»

        Скан пишет «НЕ ПРОЧИТАНО N ФАЙЛОВ — см. лог», но лог — это файл на диске
        (`D:\\AI\\tmp\\log\\plm_reader\\engine.log`), и открывать его было НЕЧЕМ. Здесь — окно:
        сразу показывает статистику ошибок по типам (главное: ЧТО и СКОЛЬКО падает),
        и кнопки «Открыть в блокноте» / «Обновить».

        Строки читаются С КОНЦА (свежие — первыми) и порциями: файл 166 МБ читать целиком нельзя.
        """
        win = tk.Toplevel(root)
        win.title("PLM Reader — лог (ошибки чтения файлов)")
        win.geometry("900x560")
        win.transient(root)
        head = ttk.Label(win, text="читаю…", padding=8)
        head.pack(anchor="w")
        body = ttk.Frame(win)
        body.pack(fill="both", expand=True, padx=8)
        tv = ttk.Treeview(body, columns=("k", "v"), show="headings", height=18)
        tv.heading("k", text="Тип ошибки / последняя строка")
        tv.heading("v", text="Сколько")
        tv.column("k", width=700, anchor="w")
        tv.column("v", width=110, anchor="e")
        sb = ttk.Scrollbar(body, orient="vertical", command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        tv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        tail = tk.Text(win, height=9, wrap="none")
        tail.pack(fill="x", padx=8, pady=(6, 0))

        def work():
            info = eng.log_stats(tail_lines=40)      # счёт по типам + хвост (движок читает сам)

            def done():
                try:
                    tv.delete(*tv.get_children())
                    for k, v in info.get("types", []):
                        tv.insert("", "end", values=(k, v))
                    head.config(text="%s  ·  строк: %s  ·  ошибок: %s  ·  размер: %.1f МБ"
                                     % (info.get("path", "?"), info.get("lines", 0),
                                        info.get("errors", 0), info.get("mb", 0.0)))
                    tail.delete("1.0", "end")
                    tail.insert("1.0", "\n".join(info.get("tail", [])))
                except Exception:
                    pass
            root.after(0, done)

        def open_ext():
            try:
                if sys.platform.startswith("win"):
                    os.startfile(eng.LOG)                                  # noqa: S606
                else:
                    subprocess.Popen(["xdg-open", eng.LOG], creationflags=CREATE)
            except Exception as e:      # noqa: BLE001
                messagebox.showwarning("Лог", "Не удалось открыть: %s\n\nФайл: %s" % (e, eng.LOG))

        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=6)
        ttk.Button(bar, text="Обновить",
                   command=lambda: threading.Thread(target=work, daemon=True).start()).pack(side="left")
        ttk.Button(bar, text="Открыть в блокноте", command=open_ext).pack(side="left", padx=6)
        ttk.Button(bar, text="Очистить лог", command=lambda: (
            eng.log_clear(), threading.Thread(target=work, daemon=True).start())).pack(side="left")
        threading.Thread(target=work, daemon=True).start()

    def show_facts():
        """Окно «Дополнительно»: интересные факты по активной базе (расчёт в фоне)."""
        win = tk.Toplevel(root)
        win.title("PLM Reader — дополнительно (интересные факты по базе)")
        win.geometry("660x470")
        win.transient(root)
        head = ttk.Label(win, text="считаю…", padding=8)
        head.pack(anchor="w")
        tv = ttk.Treeview(win, columns=("k", "v"), show="headings", height=16)
        tv.heading("k", text="Показатель")
        tv.heading("v", text="Значение")
        tv.column("k", width=210, anchor="w")
        tv.column("v", width=430, anchor="w")
        tv.pack(fill="both", expand=True, padx=8)
        warn = ttk.Label(win, text="", foreground="#a00", wraplength=630,
                         justify="left", padding=8)
        warn.pack(anchor="w")

        def work():
            lines, wrn = db_facts()

            def done():
                try:
                    tv.delete(*tv.get_children())
                    for k, v in lines:
                        tv.insert("", "end", values=(k, v))
                    head.config(text="Интересные факты по активной базе")
                    warn.config(text=wrn)
                except Exception:
                    pass
            root.after(0, done)

        threading.Thread(target=work, daemon=True).start()
        ttk.Button(win, text="Пересчитать",
                   command=lambda: threading.Thread(target=work, daemon=True).start()).pack(pady=6)
        # V114: ИНТЕРЕСНОЕ → ДЕЙСТВИЕ. «Детали-одиночки» из фактов открываются отдельным списком:
        # видно КОНКРЕТНЫЕ модели (файл есть, но ни в одной сборке не используется) — кандидаты
        # на архив/чистку склада. Раньше было только число.
        ttk.Button(win, text="🔍 Показать детали-одиночки (кандидаты на архив)",
                   command=_show_orphans).pack(pady=(0, 6))
        ttk.Button(win, text="Закрыть", command=win.destroy).pack(pady=(0, 8))

    def _open_db_admin():
        """V189: окно «Обслуживание и аудит БД» — кнопки вместо CLI-команд."""
        try:
            import engine as eng
            import plm_db_admin_win
            plm_db_admin_win.open_db_admin_window(
                root, db_path=eng.active_db(), on_after_repair=_after_repair)
        except Exception as e:                    # noqa: BLE001
            try:
                messagebox.showwarning("Аудит / БД", "Не удалось открыть окно: %s" % e)
            except Exception:
                pass

    def _after_repair():
        """V189: после очистки БД — пересборка связей и графа (в фоне), затем обновление окна."""
        def work():
            try:
                import plm_build_links
                plm_build_links.report(plm_build_links.build())
                import plm_graph_build
                plm_graph_build.report(plm_graph_build.build())
            except Exception as e:                # noqa: BLE001
                try:
                    import engine as eng
                    eng.log("db_admin: пересборка связей/графа не удалась: %s" % e)
                except Exception:
                    pass
            try:
                root.after(0, lambda: refresh_from_db("после очистки БД"))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _show_orphans():
        """Окно со списком моделей, которые нигде не используются (V114)."""
        w2 = tk.Toplevel(root)
        w2.title("PLM Reader — детали-одиночки (нигде не используются)")
        w2.geometry("900x480")
        w2.transient(root)
        head2 = ttk.Label(w2, text="считаю…", padding=8)
        head2.pack(anchor="w")
        cols2 = ("Модель", "Объём, мм³", "Ревизия", "Путь")
        tv2 = ttk.Treeview(w2, columns=cols2, show="headings", height=18)
        for cc, wd in (("Модель", 220), ("Объём, мм³", 110), ("Ревизия", 70), ("Путь", 460)):
            tv2.heading(cc, text=cc)
            tv2.column(cc, width=wd, anchor="w")
        tv2.pack(fill="both", expand=True, padx=8)

        def work2():
            rows = orphan_models(5000)

            def done2():
                try:
                    tv2.delete(*tv2.get_children())
                    for m, p, v, rv in rows:
                        tv2.insert("", "end", values=(m or "", _vol_str(v), rv or "", p or ""))
                    head2.config(text="Детали-одиночки: %d моделей (показаны первые %d). "
                                      "Это кандидаты на архив — файл есть, но ни в одну сборку не входит."
                                 % (len(rows), min(len(rows), 5000)))
                except Exception:
                    pass
            root.after(0, done2)

        threading.Thread(target=work2, daemon=True).start()
        ttk.Button(w2, text="Закрыть", command=w2.destroy).pack(pady=(0, 8))



    data = ttk.Frame(root, padding=6)
    data.pack(side="bottom", fill="x", padx=6, pady=(0, 4))    # полоса статуса — ВНИЗУ окна

    vpan = ttk.PanedWindow(root, orient="vertical")   # ВЕРХ (окно) / НИЗ (деревья) — разделитель тянется

    def _copy_status():
        """Скопировать нижнюю строку в буфер (удобно переслать ошибку целиком)."""
        try:
            txt = lbl.cget("text")
            root.clipboard_clear()
            root.clipboard_append(str(txt))
            lbl.config(text="✓ строку скопировано — вставь в чат/письмо (Ctrl+V)")
            root.after(1500, lambda: lbl.config(text=txt))
        except Exception:
            pass

    btn_copy = ttk.Button(data, text="Копировать", width=12, command=_copy_status)
    btn_copy.pack(side="right", padx=(6, 0))
    lbl = ttk.Label(data, text="готов", anchor="w", justify="left")
    lbl.pack(side="left", fill="x", expand=True)

    # ═══════ V107: ИНДИКАТОР РАБОТЫ (владелец: «не хватает индикатора процесса») ═══════
    # Крутилка + процентная полоса: показывают, что программа РАБОТАЕТ при
    # сканировании / обновлении / построении графа / поиске по базе.
    _busy = {"on": False, "i": 0, "id": None, "phase": "", "pct": None, "last": ""}
    SPIN = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    pbar = ttk.Progressbar(data, mode="determinate", length=140)
    spin = ttk.Label(data, text="", width=3, anchor="center", foreground="#2b6cb0")

    def _tick():
        if not _busy["on"]:
            return
        _busy["i"] = (_busy["i"] + 1) % len(SPIN)
        try:
            spin.config(text=SPIN[_busy["i"]])
        except Exception:
            return
        _busy["id"] = root.after(120, _tick)

    def work_start(text="работаю…", pct=None):
        """Включить индикатор: text — что делаем; pct — 0..100 или None (крутилка)."""
        _busy["on"], _busy["phase"], _busy["pct"] = True, text, pct
        try:
            if not spin.winfo_ismapped():
                spin.pack(side="left", padx=(0, 4), before=lbl)
            if pct is None:
                if pbar.winfo_ismapped():
                    pbar.pack_forget()
            else:
                if not pbar.winfo_ismapped():
                    pbar.pack(side="right", padx=(0, 6))
                pbar.config(value=pct)
            if _busy["id"] is None:
                _tick()
        except Exception:
            pass

    def work_progress(done, total):
        """Обновить процент (для скана/проверки)."""
        try:
            if not _busy["on"]:
                return
            pct = int(100.0 * done / total) if total else 0
            _busy["pct"] = pct
            if not pbar.winfo_ismapped():
                pbar.pack(side="right", padx=(0, 6))
            pbar.config(value=pct)
        except Exception:
            pass

    def work_stop(text="готов"):
        """Выключить индикатор и показать итог.

        🔴 30.10.2026 (грабля V142): итог скана (`до_scan` возвращает done/total/new/mod/
        skipped) окно показывало, но следом `work_stop()` БЕЗ аргумента перетирал его на
        «готов» — владелец не видел счётчиков, хотя данные в базе были. Теперь итоговый
        текст запоминается (ниже, msg-ветка) и при вызове без текста НЕ затирается.
        """
        if text == "готов" and _busy.get("last"):
            text = ""      # не затирать честный итог; индикатор всё равно выключим
        _busy["on"] = False
        if _busy["id"] is not None:
            try:
                root.after_cancel(_busy["id"])
            except Exception:
                pass
            _busy["id"] = None
        try:
            spin.config(text="")
            spin.pack_forget()
            pbar.pack_forget()
            if text:
                lbl.config(text=text)
        except Exception:
            pass

    root._plm_work = {"start": work_start, "progress": work_progress, "stop": work_stop}

    def _run_auto_maintain():
        """V214: ТИХОЕ автообслуживание БД после скана — итог одной строкой в строке состояния.

        Инженер видит спокойное «БД в норме» (или «оптимизирована (-N МБ)») и НЕ заходит в
        технические меню. Работает в фоне: VACUUM/дедуп не морозят окно. Сбои не ломают скан.
        """
        def work():
            try:
                import engine as _eng
                import plm_database as _dbm
                txt = _dbm.auto_maintain(_eng.active_db())
                try:                              # V226: лёгкий статус превью (после скана, в фоне)
                    import plm_db_worker as _w
                    _d = _w.diagnose(_eng.active_db())
                    if _d.get("ok"):
                        txt = (txt or "") + " · превью %s/%s · кэш %s · сироты %s" % (
                            _d.get("media_verified"), _d.get("snapshots"),
                            _d.get("cache_available"), _d.get("orphans"))
                except Exception:                 # noqa: BLE001
                    pass
            except Exception as e:                # noqa: BLE001
                try:
                    import engine as _eng2
                    _eng2.log("auto_maintain: %s" % e)
                except Exception:
                    pass
                return

            def done():
                try:
                    cur = str(lbl.cget("text") or "")
                    lbl.config(text=(cur + " · " + txt) if cur else txt)
                    _busy["last"] = lbl.cget("text")
                except Exception:
                    pass
            try:
                root.after(0, done)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    # НИЖНЯЯ ПОЛОСА (дерево производства) — прижата к низу окна, видна на ЛЮБОЙ вкладке
    lpane = ttk.Frame(vpan)
    # lpane добавляем в разделитель ПОСЛЕ nb (ниже) — иначе верх/низ поменяются местами

    def _status_menu(event):
        m = tk.Menu(root, tearoff=0)
        m.add_command(label="Копировать строку", command=_copy_status)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    lbl.bind("<Button-3>", _status_menu)          # ПКМ по строке = меню «Копировать»

    def _wrap_data(event=None):
        try:
            lbl.config(wraplength=max(240, root.winfo_width() - 80))   # текст не пропадает в узком окне
        except Exception:
            pass

    root.bind("<Configure>", _wrap_data)

    nb = ttk.Notebook(vpan)
    vpan.add(nb, weight=1)                    # ВЕРХ: список изделий (Проводник/Дерево/Таблица)
    vpan.add(lpane, weight=1)                 # НИЗ: детали (4 вкладки) — поле делится ПОПОЛАМ
    lhost.pack(side="left", fill="y", padx=(6, 0), pady=6)     # 07.10.2026: настройки — СЛЕВА
    vpan.pack(side="left", fill="both", expand=True, padx=6, pady=(0, 6))

    def _half_sash():
        """Разделитель — ровно в половину. Ложь, пока окно ещё не разложено (иначе sash
        встаёт на минимум и получается «верх свёрнут, низ на всё окно»)."""
        try:
            h = vpan.winfo_height()
            if h < 200:
                return False
            vpan.sashpos(0, max(150, h // 2))
            return True
        except Exception:
            return False

    def _half_try(n=0):
        """07.10.2026: повторяем, пока у разделителя не появится настоящая высота."""
        if getattr(root, "_plm_sash_user", False):
            return
        if not _half_sash() and n < 15:
            root.after(150, lambda: _half_try(n + 1))

    vpan.bind("<ButtonRelease-1>", lambda e: setattr(root, "_plm_sash_user", True))
    root.after(200, _half_try)
    tab_table = ttk.Frame(nb)                 # Таблица — плоский вид данных базы (третья вкладка)
    tab_tree = ttk.Frame(nb)                  # Дерево — иерархия ТЕХ ЖЕ данных (папки → файлы) (вторая)
    nb.add(tab_tree, text=" Дерево ")
    nb.add(tab_table, text=" Таблица ")

    # --- ДЕРЕВО: фильтр по ВСЕЙ базе + иерархия папок (ленивая, из базы) ---
    import engine as eng

    # --- ПРОВОДНИК: папки склада иерархией (ленивая, из базы) — как в Проводнике Windows ---
    tab_expl = ttk.Frame(nb)
    nb.insert(0, tab_expl, text=" Проводник ")     # Проводник — ПЕРВАЯ вкладка

    # ==== 08.10.2026 (V84): вкладка «Обзор» — сводка по ВСЕЙ базе. V88: перенесена СЮДА
    # из нижнего ноутбука: низ показывает только выбранное сверху, а «Обзор» к выбору
    # не привязан (сводка по всей базе) — его вкладка живёт в ВЕРХНЕМ окне ====
    lov = ttk.Frame(nb, padding=4)
    nb.add(lov, text=" Обзор ")                           # последняя вкладка верхнего окна
    ovs_sum = ttk.Label(lov, text="сводка по базе: статистика · горячие правки · старые · сироты · дубли · авторы")
    ovs_sum.pack(anchor="w")
    ovctl = ttk.Frame(lov)
    ovctl.pack(anchor="w", pady=2)
    ttk.Button(ovctl, text="Обновить", command=lambda: _overview_show(True)).pack(side="left")
    ttk.Label(ovctl, text="← сводка по ВСЕЙ базе; горячие — 30 дней, старые — 2 года; "
                          "ДВОЙНОЙ клик по строке = нижнее окно перейдёт на модель",
              foreground="#666").pack(side="left", padx=6)
    ovbox = ttk.Frame(lov)
    ovbox.pack(fill="both", expand=True)
    otv = tk.Text(ovbox, font=("Consolas", 9), wrap="none", bg="#fbfbfb", state="disabled")
    ovs = ttk.Scrollbar(ovbox, orient="vertical", command=otv.yview)
    otv.configure(yscrollcommand=ovs.set)
    ovs.pack(side="right", fill="y")
    otv.pack(side="left", fill="both", expand=True)

    # ==== V91: вкладка «Карта» — treemap-тепло ВСЕЙ базы (папки → модели, цвет = свежесть) ====
    tab_map = ttk.Frame(nb, padding=4)
    nb.add(tab_map, text=" Карта ")                           # 5-я вкладка верхнего окна
    maps_sum = ttk.Label(tab_map, text="карта базы: папки склада размером по числу моделей, "
                                       "цвет ячейки — свежесть (оранжевый = правки за 30 дней)")
    maps_sum.pack(anchor="w")
    mpctl = ttk.Frame(tab_map)
    mpctl.pack(anchor="w", pady=2)
    ttk.Button(mpctl, text="Обновить", command=lambda: _map_show(True)).pack(side="left")
    ttk.Button(mpctl, text="ⓘ что это", command=lambda: _map_help()).pack(side="left", padx=(6, 0))
    btn_map_back = ttk.Button(mpctl, text="← Все папки", state="disabled",
                              command=lambda: _map_open(""))
    btn_map_back.pack(side="left", padx=(6, 0))
    ttk.Button(mpctl, text="−", width=2, command=lambda: _map_zoom(1 / 1.25)).pack(side="left", padx=(8, 0))
    ttk.Button(mpctl, text="+", width=2, command=lambda: _map_zoom(1.25)).pack(side="left")
    ttk.Label(mpctl, text="колесо = прокрутка/масштаб · тянуть = двигать · Shift+колесо = вбок",
              foreground="#666").pack(side="left", padx=8)
    mp_leg = tk.Canvas(mpctl, height=16, highlightthickness=0, bg="#f4f5f7")
    _lx = 2
    for _txt, _col in (("≤30 дней", "#e8963d"), ("< 6 мес", "#e8c93d"), ("< 1 год", "#a8cbe8"),
                       ("< 2 года", "#7fa3c4"), ("старые/нет данных", "#b8bfc7")):
        mp_leg.create_rectangle(_lx, 2, _lx + 12, 14, fill=_col, outline="#999")
        mp_leg.create_text(_lx + 16, 8, anchor="w", text=_txt, font=("Segoe UI", 8))
        _lx += 16 + int(7.0 * len(_txt)) + 14
    mp_leg.config(width=_lx + 2)
    mp_leg.pack(side="left", padx=10)
    mpbox = ttk.Frame(tab_map)
    mpbox.pack(fill="both", expand=True)
    mpbox.rowconfigure(0, weight=1)
    mpbox.columnconfigure(0, weight=1)
    map_canvas = tk.Canvas(mpbox, bg="#fbfbfb", highlightthickness=0)
    mp_ys = ttk.Scrollbar(mpbox, orient="vertical", command=map_canvas.yview)
    mp_xs = ttk.Scrollbar(mpbox, orient="horizontal", command=map_canvas.xview)
    map_canvas.configure(yscrollcommand=mp_ys.set, xscrollcommand=mp_xs.set)
    map_canvas.grid(row=0, column=0, sticky="nsew")
    mp_ys.grid(row=0, column=1, sticky="ns")
    mp_xs.grid(row=1, column=0, sticky="ew")
    # 🔴 V212 (S4): ПОДСКАЗКА ПРИ НАВЕДЕНИИ (владелец: «непонятно, из чего блок/что значит цвет»).
    # Легенда цвета уже есть выше (mp_leg); это — построчная расшифровка конкретного блока.
    maps_tip = ttk.Label(tab_map, text=_MAP_TIP_HINT, foreground="#555")
    maps_tip.pack(anchor="w")
    map_canvas.bind("<Button-1>", lambda ev: _map_press(ev))
    map_canvas.bind("<B1-Motion>", lambda ev: _map_drag(ev))
    map_canvas.bind("<ButtonRelease-1>", lambda ev: _map_release(ev))
    map_canvas.bind("<Motion>", lambda ev: _map_motion(ev))   # «рука» над папкой/моделью
    map_canvas.bind("<MouseWheel>", lambda ev: _map_wheel(ev))
    map_canvas.bind("<Configure>", lambda ev: _map_resize())

    # ==== V95: вкладка «Река» — таймлайн правок журнала (потоки моделей по месяцам) ====
    tab_river = ttk.Frame(nb, padding=4)
    nb.add(tab_river, text=" Река ")                           # 6-я вкладка верхнего окна
    rv_sum = ttk.Label(tab_river, text="река правок: потоки изменений журнала по месяцам")
    rv_sum.pack(anchor="w")
    rvctl = ttk.Frame(tab_river)
    rvctl.pack(anchor="w", pady=2)
    ttk.Button(rvctl, text="Обновить", command=lambda: _river_show(True)).pack(side="left")
    ttk.Button(rvctl, text="ⓘ что это", command=lambda: _river_help()).pack(side="left", padx=(6, 0))
    ttk.Label(rvctl, text="шаг:").pack(side="left", padx=(8, 2))
    rv_step = ttk.Combobox(rvctl, values=("авто", "день", "неделя", "месяц"),
                           state="readonly", width=7)
    try:                                         # 🔴 V212: старт из реестра («река: шаг»)
        rv_step.set(str(settings.get("river_step", "неделя") or "неделя"))
    except Exception:
        rv_step.set("неделя")                    # V97: по умолчанию неделя (журнал короткий)
    rv_step.bind("<<ComboboxSelected>>", lambda ev: (_river_persist(), _river_show(True)))
    rv_step.pack(side="left")
    ttk.Label(rvctl, text="периодов:").pack(side="left", padx=(6, 2))
    rv_back = ttk.Spinbox(rvctl, from_=0, to=400, width=4,
                          command=lambda: (_river_persist(), _river_show(True)))
    try:                                         # 🔴 V212: старт из реестра («река: периодов»)
        rv_back.set(max(0, min(400, int(settings.get("river_periods", 0) or 0))))
    except Exception:
        rv_back.set(0)                           # 0 = весь журнал целиком
    rv_back.pack(side="left")
    rv_new = ttk.Checkbutton(rvctl, text="+ новые (скан)",
                             command=lambda: (_river_persist(), _river_show(True)))
    try:                                         # 🔴 V212: старт из реестра («река: новые»)
        if settings.get("river_new"):
            rv_new.state(["selected"])
    except Exception:
        pass
    rv_new.pack(side="left", padx=(6, 0))
    ttk.Label(rvctl, text="топ:").pack(side="left", padx=(8, 2))
    rv_top = ttk.Spinbox(rvctl, from_=5, to=20, width=3,
                         command=lambda: (_river_persist(), _river_show(True)))
    try:                                         # 🔴 V212: старт из реестра («река: потоков»)
        rv_top.set(max(5, min(20, int(settings.get("river_top", 10) or 10))))
    except Exception:
        rv_top.set(10)
    rv_top.pack(side="left")

    # ==== 28.11.2026 (V221): вкладка «API» — управление PLM без вспомогательных скриптов.
    # ИИ кладёт JSON в api\in — PLM исполняет и кладёт ответ в api\out. Здесь — живой журнал.
    tab_api = ttk.Frame(nb, padding=4)
    nb.add(tab_api, text=" API ")
    ttk.Label(tab_api, text="API: управление без скриптов — команда в api\\in\\*.json → ответ в api\\out\\*.json "
                            "(каркас plm_api.py, 21 команда)").pack(anchor="w")
    apictl = ttk.Frame(tab_api)
    apictl.pack(anchor="w", pady=2)
    ttk.Button(apictl, text="Обновить журнал",
               command=lambda: _api_refresh_log()).pack(side="left")
    ttk.Button(apictl, text="Открыть папку API",
               command=lambda: _api_open_dir()).pack(side="left", padx=6)
    ttk.Label(apictl, text="сколько команд исполнено — счётчик ниже; журнал: api\\out\\_api_journal.log",
              foreground="#666").pack(side="left", padx=6)
    apibox = ttk.Frame(tab_api)
    apibox.pack(fill="both", expand=True)
    atv = tk.Text(apibox, font=("Consolas", 9), wrap="none", bg="#fbfbfb", state="disabled")
    asb = ttk.Scrollbar(apibox, orient="vertical", command=atv.yview)
    atv.configure(yscrollcommand=asb.set)
    asb.pack(side="right", fill="y")
    atv.pack(side="left", fill="both", expand=True)

    def _api_dir():
        return os.path.join(os.path.dirname(os.path.abspath(__file__)), "api")

    def _api_refresh_log():
        try:
            jp = os.path.join(_api_dir(), "out", "_api_journal.log")
            atv.configure(state="normal")
            atv.delete("1.0", "end")
            if os.path.isfile(jp):
                with open(jp, encoding="utf-8", errors="replace") as fh:
                    lines = fh.readlines()[-400:]
                atv.insert("end", "".join(lines))
            else:
                atv.insert("end", "журнал пока пуст: %s\n" % jp)
            atv.see("end")
            atv.configure(state="disabled")
        except Exception as exc:  # noqa: BLE001
            try:
                atv.insert("end", "ошибка чтения журнала: %s\n" % exc)
            except Exception:
                pass

    def _api_open_dir():
        try:
            subprocess.Popen(["explorer", _api_dir()], creationflags=CREATE)
        except Exception:
            pass

    def _river_persist():
        """V216: запомнить панель «Река» в settings.json.

        Раньше виджеты только ЧИТАЛИ реестр, а `save_ui` их не писал ⇒ при перезапуске окна
        шаг/периоды/топ/«+ новые» сбрасывались на дефолты. Теперь пишем при любом изменении.
        """
        try:
            settings.update({"river_step": rv_step.get(),
                             "river_periods": int(rv_back.get() or 0),
                             "river_top": int(rv_top.get() or 10),
                             "river_new": bool(rv_new.instate(["selected"]))})
            save_settings()
        except Exception:
            pass
    ttk.Button(rvctl, text="−", width=2,
               command=lambda: _river_zoom(1 / 1.25)).pack(side="left", padx=(8, 0))
    ttk.Button(rvctl, text="+", width=2, command=lambda: _river_zoom(1.25)).pack(side="left")
    ttk.Label(rvctl, text="клик по потоку = модель · колесо = прокрутка/масштаб · тянуть = двигать",
              foreground="#666").pack(side="left", padx=8)
    rvbox = ttk.Frame(tab_river)
    rvbox.pack(fill="both", expand=True)
    rvbox.rowconfigure(0, weight=1)
    rvbox.columnconfigure(0, weight=1)
    river_canvas = tk.Canvas(rvbox, bg="#fbfbfb", highlightthickness=0)
    rv_ys = ttk.Scrollbar(rvbox, orient="vertical", command=river_canvas.yview)
    rv_xs = ttk.Scrollbar(rvbox, orient="horizontal", command=river_canvas.xview)
    river_canvas.configure(yscrollcommand=rv_ys.set, xscrollcommand=rv_xs.set)
    river_canvas.grid(row=0, column=0, sticky="nsew")
    rv_ys.grid(row=0, column=1, sticky="ns")
    rv_xs.grid(row=1, column=0, sticky="ew")
    river_canvas.bind("<Button-1>", lambda ev: _river_press(ev))
    river_canvas.bind("<B1-Motion>", lambda ev: _river_drag(ev))
    river_canvas.bind("<ButtonRelease-1>", lambda ev: _river_release(ev))
    river_canvas.bind("<Motion>", lambda ev: _river_motion(ev))
    river_canvas.bind("<MouseWheel>", lambda ev: _river_wheel(ev))
    river_canvas.bind("<Configure>", lambda ev: _river_resize())

    ebar = ttk.Frame(tab_expl, padding=(6, 4))
    ebar.pack(fill="x")
    ttk.Button(ebar, text="Обновить", command=lambda: fill_explorer()).pack(side="left", padx=4)
    esum = ttk.Label(ebar, text="")
    esum.pack(side="left", padx=10)
    ebody = ttk.Frame(tab_expl)
    ebody.pack(fill="both", expand=True, padx=6, pady=(0, 6))
    ebody.rowconfigure(0, weight=1)
    ebody.columnconfigure(0, weight=1)
    ECOLS = ("Тип", "Файл", "Обозначение", "Наименование", "Материал", "Объём, мм³",
             "Ревизия", "Роль", "Путь")
    eview = ttk.Treeview(ebody, columns=ECOLS, show="tree headings", height=18)
    eview.heading("#0", text="папка / файл")
    eview.column("#0", width=300, anchor="w")
    for c in ECOLS:
        eview.heading(c, text=c)
        eview.column(c, width=COLS_WIDTH.get(c, 130), anchor="w")
    evs = ttk.Scrollbar(ebody, orient="vertical", command=eview.yview)
    ehs = ttk.Scrollbar(ebody, orient="horizontal", command=eview.xview)
    eview.configure(yscrollcommand=evs.set, xscrollcommand=ehs.set)
    eview.grid(row=0, column=0, sticky="nsew")
    evs.grid(row=0, column=1, sticky="ns")
    ehs.grid(row=1, column=0, sticky="ew")
    _EFOLD, _EFILE, _EDONE = {}, {}, set()

    def _e_short(p):
        return p if len(p) <= 90 else "…" + p[-88:]

    def _expl_root_paths():
        """Корни ПРОВОДНИКА: сначала папки окна (основная + Папка2), затем корни базы."""
        win = [r for r in roots_of(e_folder.get(), e_folder2.get()) if os.path.isdir(r)]
        if win:
            try:
                c = db_conn()
                have = set(r[0] for r in c.execute("SELECT path FROM folders"))
                c.close()
                known = [r for r in win if r in have]
                return known or win
            except Exception:
                return win
        try:
            c = db_conn()
            rows = [r[0] for r in c.execute(
                "SELECT path FROM folders WHERE parent NOT IN (SELECT path FROM folders) ORDER BY path")]
            c.close()
            if rows:
                return rows
        except Exception as exc:                # plm-5: тихий пропуск → журнал
            log_line("toolwin roots_by_folders: %s" % exc, "WARN")
        try:
            import engine as _e
            return json.loads(_e.meta_get("roots") or "null") or []
        except Exception:
            return []

    def _expl_data(parent):
        """Подпапки (с числами) и файлы папки — ОДНИМ соединением (без COUNT на каждую подпапку)."""
        c = db_conn()
        try:
            subs = c.execute(
                "SELECT f.path,"
                " (SELECT COUNT(*) FROM folders g WHERE g.path LIKE f.path || '\\%'),"
                " (SELECT COUNT(*) FROM snapshots s WHERE s.path LIKE f.path || '\\%')"
                " FROM folders f WHERE f.parent=? ORDER BY f.path", (parent,)).fetchall()
            files = c.execute("SELECT path,designation,name FROM snapshots WHERE folder=? "
                              "ORDER BY path", (parent,)).fetchall()
        finally:
            c.close()
        return subs, files

    def _expl_node(parent, folder, subs_n=0, files_n=0):
        n = eview.insert(parent, "end",
                         text="%s  [%d папок, %d файлов]" % (os.path.basename(folder) or folder,
                                                              subs_n, files_n),
                         values=("папка", "", "", "", "", "", "", "", _e_short(folder)))
        _EFOLD[n] = folder
        eview.insert(n, "end", text="…")          # «плюсик»: дети читаются при раскрытии
        return n

    def _expl_file_row(node, p, desig, name):
        n = eview.insert(node, "end", text=os.path.basename(p), values=(
            "файл", os.path.basename(p), desig or "", name or "", "", "", "", "", _e_short(p)))
        _EFILE[n] = p
        return n

    def _expl_more(node, rest, subs):
        """Порциями по 150 — окно не замирает, строки появляются по мере чтения."""
        for p, desig, name in rest[:150]:
            _expl_file_row(node, p, desig, name)
        if len(rest) > 150:
            root.after(1, lambda: _expl_more(node, rest[150:], subs))
        else:
            for s, sc, fc in subs:
                _expl_node(node, s, sc, fc)
            _EDONE.add(node)

    def _expl_fill(node, res=None):
        """ЛЕНИВО: показали «читаю…» → фоном читаем → рисуем порциями. Повтор не перечитывает."""
        folder = _EFOLD.get(node)
        if folder is None:
            return
        if res is None:
            if node in _EDONE:
                return
            for ch in eview.get_children(node):
                eview.delete(ch)
            eview.insert(node, "end", text="… читаю")

            def work():
                try:
                    data = _expl_data(folder)
                except Exception:
                    data = ([], [])
                try:
                    root.after(0, lambda: _expl_fill(node, data))
                except Exception:
                    pass
            threading.Thread(target=work, daemon=True).start()
            return
        subs, files = res
        for ch in eview.get_children(node):
            try:
                if eview.item(ch, "text") == "… читаю":
                    eview.delete(ch)
            except Exception:
                pass
        _expl_more(node, files, subs)

    def fill_explorer():
        eview.delete(*eview.get_children())
        _EFOLD.clear()
        _EFILE.clear()
        _EDONE.clear()
        roots = _expl_root_paths()
        cnt = {}
        if roots:
            c = db_conn()
            try:
                cnt = dict((r[0], (r[1], r[2])) for r in c.execute(
                    "SELECT f.path,"
                    " (SELECT COUNT(*) FROM folders g WHERE g.path LIKE f.path || '\\%%'),"
                    " (SELECT COUNT(*) FROM snapshots s WHERE s.path LIKE f.path || '\\%%')"
                    " FROM folders f WHERE f.path IN (%s)" % ",".join("?" * len(roots)), roots))
            except Exception:
                cnt = {}
            finally:
                c.close()
        for r in roots:
            sc, fc = cnt.get(r, (0, 0))
            _expl_node("", r, sc, fc)
        esum.config(text="корней: %d — раскрывай папки (дети читаются при раскрытии)" % len(roots))

    def _expl_dbl(event=None):
        path = _EFILE.get(eview.focus())
        if path and os.path.isfile(path):
            history_window(root, tk, ttk, filedialog,
                           "История изменений — %s" % os.path.basename(path),
                           lambda: history_rows(path, hist_settings()),
                           settings=settings, save_settings=save_settings,
                           status=os.path.basename(path))

    eview.bind("<<TreeviewOpen>>", lambda ev: _expl_fill(eview.focus()))
    eview.bind("<Double-1>", _expl_dbl)
    fill_explorer()

    _deb = {"id": None}

    def debounce(fn, ms=250):
        """Простое решение от тормозов: запускать поиск через паузу после набора.

        V103 (24.10.2026): 450 → 250 мс — фильтр теперь SQL (0.1 с), отзывчивее без нагрузки.
        """
        if _deb["id"]:
            try:
                root.after_cancel(_deb["id"])
            except Exception:
                pass
        _deb["id"] = root.after(ms, fn)

    TCOLS = ("Тип", "Файл", "Обозначение", "Наименование", "Материал", "Объём, мм³", "Ревизия", "Роль", "Путь")
    tflt = ttk.Frame(tab_tree, padding=(6, 4))
    tflt.pack(fill="x")
    ttk.Label(tflt, text="Фильтр по всей базе:").pack(side="left")
    e_tfilter = ttk.Entry(tflt, width=38)
    e_tfilter.pack(side="left", padx=4)
    e_tfilter.bind("<KeyRelease>", lambda ev: debounce(fill_tree_view))
    ttk.Button(tflt, text="Сбросить",
               command=lambda: (e_tfilter.delete(0, "end"), fill_tree_view())).pack(side="left", padx=6)

    tmode = tk.StringVar(value="plm")
    ttk.Radiobutton(tflt, text="Входимость (ПЛМ)", variable=tmode, value="plm",
                    command=lambda: fill_tree_view()).pack(side="left", padx=(10, 0))
    ttk.Radiobutton(tflt, text="Папки", variable=tmode, value="folders",
                    command=lambda: fill_tree_view()).pack(side="left", padx=(8, 0))

    tbar = ttk.Frame(tab_tree, padding=(6, 0))
    tbar.pack(fill="x")
    ttk.Button(tbar, text="СОСТАВ (вниз)", command=lambda: tree_down()).pack(side="left", padx=4)
    ttk.Button(tbar, text="ГДЕ ИСПОЛЬЗУЕТСЯ (вверх)",
               command=lambda: tree_up()).pack(side="left", padx=4)
    ttk.Button(tbar, text="ИЗМЕНЕНИЯ по изделию",
               command=lambda: changes_selected()).pack(side="left", padx=4)
    ttk.Button(tbar, text="РАЗВЕРНУТЬ ВСЁ", command=lambda: expand_all()).pack(side="left", padx=4)
    tsum = ttk.Label(tbar, text="")
    tsum.pack(side="left", padx=10)

    tbody = ttk.Frame(tab_tree)
    tbody.pack(fill="both", expand=True, padx=6, pady=(0, 6))
    tbody.rowconfigure(0, weight=1)
    tbody.columnconfigure(0, weight=1)
    tview = ttk.Treeview(tbody, columns=TCOLS, show="tree headings", height=16)
    tview.heading("#0", text="папка / узел")
    tview.column("#0", width=280, anchor="w")
    for c in TCOLS:
        tview.heading(c, text=c)
        tview.column(c, width=COLS_WIDTH.get(c, 130), anchor="w")
    tvs = ttk.Scrollbar(tbody, orient="vertical", command=tview.yview)
    ths = ttk.Scrollbar(tbody, orient="horizontal", command=tview.xview)
    tview.configure(yscrollcommand=tvs.set, xscrollcommand=ths.set)
    tview.grid(row=0, column=0, sticky="nsew")
    tvs.grid(row=0, column=1, sticky="ns")
    ths.grid(row=1, column=0, sticky="ew")
    _FOLDERS, _MODELS = {}, {}

    def _short(p):
        return p if len(p) <= 90 else "…" + p[-88:]

    def _vol(v):
        """Объём с отсевом мусора (V106): битые double (1e+290) не показываем."""
        try:
            f = float(v or 0)
        except (TypeError, ValueError):
            return ""
        return ("%.0f" % f) if (f == f and 0 < f <= 1e9) else ""

    def _win_kind(m, role, i=None):
        """V111: ТИП МОДЕЛИ в окне — СБОРКА и МАНУФАКТУРИНГ РАЗДЕЛЕНЫ.

        Владелец: «сборки ASM и сборки мануфактуринг нужно как-то разделять — сейчас в окнах,
        графах и связях это всё сборка». Признаки: роль из базы (`role='MFG'`), имя/обозначение
        с `-MFG`, расширение `.asm`/`.prt`/`.drw`. Иначе — прежние «изделие/деталь».
        """
        r = (role or "").upper()
        name = ((m or "") + " " + ((i[0] if i else "") or "")).upper()
        mfg = (r == "MFG") or ("-MFG" in name) or ("ASSEM_MFG" in name)
        if mfg:
            return "СБОРКА МФГ"                  # мануфактуринг (обработка ЧПУ) — ОТДЕЛЬНО
        ml = (m or "").lower()
        if ".asm." in ml or ml.endswith(".asm"):
            return "СБОРКА"
        if ".prt." in ml or ml.endswith(".prt"):
            return "ДЕТАЛЬ"
        if ".drw." in ml or ml.endswith(".drw"):
            return "ЧЕРТЁЖ"
        return "изделие" if (i and len(i) > 6 and (i[6] or i[7])) else "деталь"

    def _file_row(parent, p, desig, name, material, volume, rev, role):
        return tview.insert(parent, "end", values=(
            "файл", os.path.basename(p), desig or "", name or "", material or "",
            _vol(volume), rev or "", role or "", _short(p)))

    def node_add(node, folder):
        subs, files = eng.folder_children(folder)
        for p, desig, name, material, volume, rev, role in files:
            _file_row(node, p, desig, name, material, volume, rev, role)
        for s in subs:
            a, b = eng.folder_files_count(s)
            n = tview.insert(node, "end", text="%s  [%d папок, %d файлов]"
                             % (os.path.basename(s) or s, a, b),
                             values=("папка", "", "", "", "", "", "", "", _short(s)))
            _FOLDERS[n] = s
            tview.insert(n, "end", text="загрузка…")      # «плюсик» для раскрытия

    def _vals9(m, i, qty=""):
        """Строка для дерева вкладки «Дерево» (9 колонок).

        V111: ТИП с РАЗДЕЛЕНИЕМ сборки и мануфактуринга. Было «оснастка/изделие/деталь» —
        мануфактуринг терялся среди сборок. Теперь: `СБОРКА МФГ` / `СБОРКА` / `ДЕТАЛЬ` / `ЧЕРТЁЖ`,
        а для моделей из базы, у которых тип неизвестен, — прежние «изделие/деталь/оснастка».
        """
        role = (i[5] or "") if len(i) > 5 else ""
        return (_win_kind(m, role, i), m, i[0] or "", i[1] or "", i[2] or "",
                _vol(i[3] if len(i) > 3 else 0), i[4] or "", role, qty)   # V106: объём без мусора

    def _fill_node(tree_widget, node, model, with_up=True):
        """ЕДИНЫЙ строитель ветки для обеих площадок.

        состав (вниз) · ◄ отливка/заготовка · модельная оснастка (MFG) · [входит в (все сборки)].
        Возвращает (заготовок, узлов вверх, детей состава).
        """
        reg = _MODELS if tree_widget is tview else _LTREE
        vals = _vals9 if tree_widget is tview else _live_vals
        down = eng.plm_down_data(model, 1)
        der = eng.derived_bases(model)
        mfg = eng.mfg_models(model)
        up = eng.plm_up_data(model, 8) if with_up else {}
        nodes = {model} | set(down) | set(up)
        for v in list(down.values()) + list(up.values()):
            nodes |= {x[0] for x in v}
        info = eng.models_info(list(nodes))

        def row(m, qty=""):
            return vals(m, info.get(m, ("", "", "", 0, "", "", 0, 0)), qty)

        for b, k in der:
            dn0 = tree_widget.insert(
                node, "end",
                text=("◄ %s: имя не найдено (в файле только внутренний код)" % _kind(k))
                     if not b else "◄ %s: %s" % (_kind(k), b),
                values=("заготовка/отливка", b or "—", "", "", "", "", "", "", ""))
            if b:
                reg[dn0] = b                          # V81: узел «заготовка/отливка» кликабелен
                for name, how in eng.mfg_models(b, 30):
                    on = tree_widget.insert(dn0, "end", text="оснастка: %s  (%s)" % (name, how),
                                            values=("оснастка", name, "", "", "", "", "", "", ""))
                    reg[on] = name                    # V81: оснастка под заготовкой кликабельна
        if mfg:
            mn = tree_widget.insert(node, "end", open=True, text="модельная оснастка (MFG):")
            for name, how in mfg[:60]:
                on = tree_widget.insert(mn, "end", text="%s  (%s)" % (name, how),
                                        values=("оснастка", name, "", "", "", "", "", "", ""))
                reg[on] = name                        # V81: MFG-узел кликабелен
        if with_up:
            un = tree_widget.insert(node, "end", open=True, text="входит в (все сборки):")
            if not up:
                tree_widget.insert(un, "end",
                                   text="— ни в одну сборку не входит (верхнее изделие или связей нет в базе)",
                                   values=("—", "", "", "", "", "", "", "", ""))
            else:
                stack = [(un, model, 1)]
                while stack:
                    pn, m, depth = stack.pop()
                    for p2, q in up.get(m, []):
                        nn = tree_widget.insert(pn, "end", text="%s  ↑ x%d" % (p2, q), values=row(p2, "x%d" % q))
                        reg[nn] = p2                  # V81: узел «входит в (все сборки)» кликабелен
                        if depth < 8:
                            stack.append((nn, p2, depth + 1))
        cn = tree_widget.insert(node, "end", open=True, text="состав:")
        kids = down.get(model) or eng.plm_children(model)
        if not kids:
            tree_widget.insert(cn, "end", text="— в базе нет состава для этого изделия",
                               values=("—", "", "", "", "", "", "", "", ""))
        else:
            for c, q in kids:
                n = tree_widget.insert(cn, "end", text="%s  x%d" % (c, q), values=row(c, "x%d" % q))
                reg[n] = c
                tree_widget.insert(n, "end", text="загрузка…")
        made = eng.derived_children(model)          # 07.10.2026: что СДЕЛАНО из неё (копии/производные)
        if made:
            md = tree_widget.insert(node, "end", open=bool(made),
                                    text="сделано из неё (копии/производные): %d" % len(made))
            for c, k in made[:60]:
                nn = tree_widget.insert(md, "end", text="%s  (%s)" % (c, _kind(k)), values=row(c))
                reg[nn] = c
                tree_widget.insert(nn, "end", text="загрузка…")
            if len(made) > 60:
                tree_widget.insert(md, "end", text="… ещё %d" % (len(made) - 60))
        return len(der), sum(len(v) for v in up.values()), len(kids)

    def _model_values(m):
        i = eng.models_info([m]).get(m, ("", "", "", 0, "", "", 0, 0))
        return _vals9(m, i)

    def _kind(k):
        return {"наследование": "заготовка", "производная": "отливка",
                "копия": "модель скопирована от",
                "hash": "заготовка/отливка"}.get(k, "заготовка/отливка")

    def _resolve(base, models):
        for cand in (base, base + ".prt", base + ".asm"):
            if cand in models:
                return cand
        return ""

    def node_add_model(node, model):
        """Вкладка «Дерево»: тот же строитель ветки, что и в нижнем окне (состав/отливки/оснастка/входит в)."""
        return _fill_node(tview, node, model, with_up=True)

    def on_open(event=None):
        node = tview.focus()
        folder = _FOLDERS.get(node)
        model = _MODELS.get(node)
        if not (folder or model):
            return
        kids = tview.get_children(node)
        if kids and tview.item(kids[0], "text") == "загрузка…":
            tview.delete(*kids)
            if folder:
                node_add(node, folder)
            else:
                node_add_model(node, model)

    tview.bind("<<TreeviewOpen>>", on_open)
    def _dbl_click():
        """Двойной щелчок по строке: изделие есть → вкладка «История файла»; нет (папка) → карточка."""
        m = _sel_model()
        if m:
            _last["model"] = m
            _last.pop("lroot", None)
            try:
                lnb.select(lhist)
            except Exception:
                pass
            _hist_show(m)
        else:
            open_detail()

    tview.bind("<Double-1>", lambda ev: _dbl_click())      # двойной щёлчок — история файлов изделия

    def fill_tree_view():
        text = e_tfilter.get().strip()
        tview.delete(*tview.get_children())
        _FOLDERS.clear()
        _MODELS.clear()
        if tmode.get() == "plm":                  # ДЕРЕВО ВХОДИМОСТИ (ПЛМ): состав вниз, входимость вверх
            if text:
                rows = eng.find_plm_models(text)
                for m, files, pars in rows:
                    v = list(_model_values(m))
                    v[8] = "файлов %d · входит в %d" % (files, pars)
                    tview.insert("", "end", text=m, values=v)
                tsum.config(text="моделей по фильтру: %d" % len(rows))
            else:
                tops = eng.plm_tops(6000)
                info = eng.models_info(tops)
                rn = tview.insert("", "end", open=True,
                                  text="ВСЁ ПРОИЗВОДСТВО — верхних сборок %d из %d"
                                       % (len(tops), eng.count_tops()))
                for m in tops:
                    v = info.get(m, ("", "", "", 0, "", "", 0, 0))
                    n = tview.insert(rn, "end", text=m, values=_vals9(m, v))
                    _MODELS[n] = m
                    tview.insert(n, "end", text="загрузка…")
                tsum.config(text="верхних сборок %d · раскрывай узлы или жми РАЗВЕРНУТЬ ВСЁ" % len(tops))
            return
        if text:
            rows = eng.search_files(text)
            for p, folder, desig, name, material, volume, rev, role in rows:
                _file_row("", p, desig, name, material, volume, rev, role)
            tsum.config(text="показано %d (фильтр по всем словам)" % len(rows))
        else:
            for r in scan_roots(e_folder.get(), e_folder2.get(), settings.get("folders")):
                a, b = eng.folder_files_count(r)
                n = tview.insert("", "end", text="%s  [%d папок, %d файлов]" % (r, a, b),
                                 values=("корень", "", "", "", "", "", "", "", ""))
                _FOLDERS[n] = r
                tview.insert(n, "end", text="загрузка…")
            s = eng.summary()
            tsum.config(text="в базе изделий %d (файлов с копиями версий %d) · изменений %d"
                        % (s.get("models", 0), s.get("snapshots", 0), s.get("changes", 0)))

    def expand_all():
        """ПОЛНОЕ дерево: в режиме Входимость строится одним заходом из базы (быстро)."""
        if e_tfilter.get().strip():
            tsum.config(text="сначала сбрось фильтр — тогда разверну полное дерево")
            return
        t0 = time.time()
        if tmode.get() == "plm":
            tops, children, info, derived = eng.plm_tree_data()
            tview.delete(*tview.get_children())
            _MODELS.clear()
            _FOLDERS.clear()
            cap, n = 60000, 0
            rn = tview.insert("", "end", open=True,
                              text="ВСЁ ПРОИЗВОДСТВО — верхних сборок %d" % len(tops))
            stack = [(rn, m, 1, frozenset((m,)), "") for m in reversed(tops)]
            while stack and n < cap:
                parent, model, depth, path, label = stack.pop()
                v = _vals9(model, info.get(model, ("", "", "", 0, "", "", 0, 0)))
                node = tview.insert(parent, "end", text=label + model, values=v, open=True)
                _MODELS[node] = model
                n += 1
                if depth >= 12:                     # предел глубины
                    continue
                for c, q in reversed(children.get(model, [])):
                    if n < cap and c not in path:   # защита от циклов по ветке
                        stack.append((node, c, depth + 1, path | {c}, ""))
                for b, k in reversed(derived.get(model, [])):    # заготовка/отливка
                    base = _resolve(b, info)
                    lbl = "◄ %s: " % _kind(k)
                    if not base:
                        tview.insert(node, "end", text=lbl + b + "  (нет в базе)",
                                     values=("заготовка", b, "", "", "", "", "", "", ""))
                    elif base not in path and n < cap:
                        stack.append((node, base, depth + 1, path | {base}, lbl))
            tsum.config(text="построено узлов: %d за %.1f с%s"
                        % (n, time.time() - t0, " (достигнут предел)" if stack else ""))
            return
        limit_nodes = 6000
        queue = list(tview.get_children(""))
        cnt = 0
        while queue and cnt < limit_nodes:
            node = queue.pop(0)
            if node in _FOLDERS:
                kids = tview.get_children(node)
                if kids and tview.item(kids[0], "text") == "загрузка…":
                    tview.delete(*kids)
                    node_add(node, _FOLDERS[node])
            tview.item(node, open=True)
            queue.extend(tview.get_children(node))
            cnt += 1
            if cnt % 40 == 0:
                tsum.config(text="разворачиваю папки… узлов %d" % cnt)
                try:
                    root.update_idletasks()
                except Exception:
                    pass
        tsum.config(text="развёрнуто узлов: %d за %.1f с%s"
                    % (cnt, time.time() - t0, " (предел)" if queue else ""))

    def purge_folder():
        f = norm_path(e_folder.get()) if e_folder.get().strip() else ""
        if not f:
            roots = eng.base_roots()
            f = roots[0] if roots else ""
        return f

    def _text_window(title, head, text, note=""):
        """Окно с текстом (план ПУРГЕ, итоги): видно с ЛЮБОЙ вкладки, можно скопировать целиком."""
        win = tk.Toplevel(root)
        win.title(title)
        win.geometry("920x520")
        ttk.Label(win, text=head, padding=(8, 6)).pack(anchor="w")
        box = ttk.Frame(win, padding=6)
        box.pack(fill="both", expand=True)
        t = tk.Text(box, wrap="none")
        sb = ttk.Scrollbar(box, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=sb.set)
        t.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")
        t.insert("end", text)
        foot = ttk.Frame(win, padding=6)
        foot.pack(fill="x")
        ttk.Button(foot, text="Копировать всё",
                   command=lambda: (root.clipboard_clear(),
                                    root.clipboard_append(text))).pack(side="left")
        ttk.Button(foot, text="Закрыть", command=win.destroy).pack(side="left", padx=6)
        if note:
            ttk.Label(foot, text=note, foreground="#666").pack(side="left", padx=10)
        return win

    def purge_show():
        """ПЛАН чистки версий (файлы НЕ трогаются): отдельное окно + статус + отчёт в log\\reports."""
        folder = purge_folder()
        plan = eng.purge_plan(folder or None, int(e_keep.get() or 2))
        txt = eng.purge_plan_text(plan)
        head = ("Purge-план: лишних версий %d · освободится %.1f МБ · папка %s"
                % (plan["count"], plan["bytes"] / 1048576.0, folder or "вся база"))
        log_line("purge plan: %s — лишних %d, %.1f МБ"
                 % (folder or "вся база", plan["count"], plan["bytes"] / 1048576.0))
        rep = ""
        try:
            rep = os.path.join(REPORTS_DIR,
                               "PURGE_plan_%s.txt" % datetime.datetime.now().strftime("%Y-%m-%d_%H%M"))
            os.makedirs(REPORTS_DIR, exist_ok=True)
            with open(rep, "w", encoding="utf-8") as f:
                f.write(txt)
        except Exception as exc:                # plm-5: тихий пропуск → журнал
            log_line("toolwin purge_report_write: %s" % exc, "ERROR")
        lbl.config(text=head + (" · отчёт: %s" % os.path.basename(rep) if rep else ""))
        _text_window("Purge: ПЛАН (файлы не трогаются)", head, txt,
                     "отчёт: %s" % (os.path.basename(rep) if rep else "не сохранён"))

    def purge_run():
        """Перенос лишних версий в БЭКАП — встроенным движком ПЛМ (внешний purge_versions не нужен)."""
        from tkinter import messagebox as mb
        folder = purge_folder()
        plan = eng.purge_plan(folder or None, int(e_keep.get() or 2))
        if not plan["count"]:
            lbl.config(text="Purge: чистить нечего — лишних версий нет")
            return
        if not folder or not os.path.isdir(folder):
            lbl.config(text="Purge: выбери существующую папку (кнопка «⚙ НАСТРОЙКИ…»)")
            return
        keep = int(e_keep.get() or 2)
        try:                                      # V99: папка бэкапа из настроек (пусто = как раньше)
            user_bdir = (settings.get("purge_backup_dir") or "").strip()
        except Exception:
            user_bdir = ""
        bdir = (os.path.join(user_bdir, datetime.datetime.now().strftime("%Y%m%d"))
                if user_bdir else os.path.join(folder, "_purge_backup"))
        if not mb.askyesno("Purge",
                           "Перенести в БЭКАП %d лишних версий (%.1f МБ)?\n%s\n\n"
                           "Удаления нет: файлы уедут в %s"
                           % (plan["count"], plan["bytes"] / 1048576.0, folder, bdir)):
            lbl.config(text="Purge: отменено")
            return

        def work():
            try:
                rep = eng.purge_execute(folder, keep, bdir, items=plan["candidates"])
                out = ("перенесено %d версий, освобождено %.1f МБ, за %.1f с\nбэкап: %s"
                       % (len(rep["перенесено"]), rep["освобождено_байт"] / 1048576.0,
                          rep["seconds"], bdir))
                if rep["пропущено_с_причиной"]:
                    out += "\nпропущено: " + "; ".join(rep["пропущено_с_причиной"][:20])
            except Exception as e:
                out = "ОШИБКА: %s" % e
            log_line("purge execute: %s -> %s" % (folder, out.split("\n")[0]))

            def done():
                head = "Purge: %s" % out.split("\n")[0]
                lbl.config(text=head)
                _text_window("Purge: перенос в бэкап — результат", head, out, bdir)

            try:
                root.after(0, done)
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()
        lbl.config(text="Purge: переношу лишние версии в бэкап…")

    def purge_rollback():
        """V265 (фикс P13): откат Purge строго по сохранённому плану (engine.rollback_purge).
        План — последний в плановой папке, или план_id вводом; подтверждение — обязательно."""
        from tkinter import messagebox as mb, simpledialog
        folder = purge_folder()
        if not folder or not os.path.isdir(folder):
            lbl.config(text="Purge откат: выбери существующую папку (кнопка «⚙ НАСТРОЙКИ…»)")
            return
        try:
            user_bdir = (settings.get("purge_backup_dir") or "").strip()
        except Exception:
            user_bdir = ""
        bdir = user_bdir or os.path.join(folder, "_purge_backup")
        # план лежит в папке `_purge_backup`, а не в dated-подпапке исполнения — как в engine
        base = bdir if os.path.basename(bdir) == "_purge_backup" else \
            (os.path.dirname(bdir) if os.path.basename(os.path.dirname(bdir)) == "_purge_backup" else bdir)
        pid = ""
        try:
            plans = sorted((f for f in os.listdir(base)
                            if f.startswith("plan_") and f.endswith(".json")),
                           key=lambda f: os.path.getmtime(os.path.join(base, f)))
            if plans:
                pid = plans[-1][5:-5]
        except Exception as e:
            log_line("purge rollback: плановая папка не прочитана (%s)" % e)
        pid = simpledialog.askstring("Purge откат",
                                     "plan_id (пусто = последний: %s)" % (pid or "—"),
                                     parent=root) or pid
        if not pid:
            lbl.config(text="Purge откат: планов нет в %s" % base)
            return
        if not mb.askyesno("Purge откат",
                           "Откатить план %s?\nФайлы вернутся из бэкапа СТРОГО по плану; "
                           "занятые оригиналы будут пропущены.\nПлановая папка: %s" % (pid, base)):
            lbl.config(text="Purge откат: отменено")
            return
        try:
            rep = eng.rollback_purge(pid, dry=False, backup_dir=base)
        except Exception as e:
            log_line("purge rollback: ОШИБКА (%s)" % e)
            lbl.config(text="Purge откат: ОШИБКА: %s" % e)
            return
        out = ("план %s — записей %d, восстановлено %d, пропущено %d, за %.1f с\nфайл плана: %s"
               % (rep["plan_id"], rep["записей"], len(rep["восстановлено"]),
                  len(rep["пропущено_с_причиной"]), rep["seconds"], rep["plan_file"]))
        if rep["пропущено_с_причиной"]:
            out += "\nпропущено: " + "; ".join(rep["пропущено_с_причиной"][:20])
        log_line("purge rollback: план %s — восстановлено %d, пропущено %d"
                 % (pid, len(rep["восстановлено"]), len(rep["пропущено_с_причиной"])))
        head = "Purge откат: %s" % out.split("\n")[0]
        lbl.config(text=head)
        _text_window("Purge: откат по плану — результат", head, out, base)

    def _lout(text):
        """Окно вывода кнопок вкладки «Дерево» — перенесено в «Дерево связей» (среднее окно убрано)."""
        try:
            lout.delete("1.0", "end")
            lout.insert("end", text)
            lnb.select(llinks)
        except Exception:
            pass

    def say(fn, *a):
        import contextlib
        import io
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                fn(*a)
        except Exception as e:
            buf.write("ОШИБКА: %s" % e)
        _lout(buf.getvalue().rstrip())

    def cap(fn, *a):
        """Захватить вывод CLI-функции движка в строку (для текстового дерева)."""
        import contextlib
        import io
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                fn(*a)
        except Exception as e:
            buf.write("ОШИБКА: %s: %s" % (type(e).__name__, e))
        return buf.getvalue().rstrip()

    def _sel_model():
        sel = tview.selection()
        if not sel:
            return ""
        vals = tview.item(sel[0], "values")
        return eng.stem(vals[1]) if len(vals) > 1 and vals[1] else ""

    def where_selected():
        m = _sel_model()
        say(eng.do_where, m) if m else _lout("выбери строку-файл в дереве")

    def tree_down():
        m = _sel_model()
        say(eng.do_tree, m, 4) if m else _lout("выбери изделие в дереве")

    def tree_up():
        m = _sel_model()
        say(eng.do_tree_up, m, 4) if m else _lout("выбери изделие в дереве")

    def changes_selected():
        m = _sel_model()
        say(eng.do_changes_model, m, 200) if m else _lout("выбери строку-файл в дереве")

    def open_detail(model=None):
        """Карточка изделия (двойной щёлчок): паспорт + файлы; сбоку — история/входимость/состав/заготовка."""
        model = (model or _sel_model()).strip()
        if not model:
            return
        title = "Изделие %s" % model
        w = _WINS.get(title)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            w.focus_force()
            return
        win = tk.Toplevel(root)
        _WINS[title] = win
        win.title(title)
        win.geometry("1000x580")
        left = ttk.Frame(win, padding=8)
        left.pack(side="left", fill="y")
        (desig, name, mat, vol, rev, role), files, pars = eng.model_info(model)
        ttk.Label(left, text=model, font=("Segoe UI", 11, "bold")).pack(anchor="w")
        for k, v in (("Обозначение", desig), ("Наименование", name), ("Материал", mat),
                     ("Объём, мм³", ("%.0f" % vol) if vol else ""), ("Ревизия", rev),
                     ("Роль", role), ("Файлов", files), ("Входит в сборок", pars)):
            ttk.Label(left, text="%s: %s" % (k, v if v not in ("", 0, None) else "—")).pack(anchor="w")
        ttk.Separator(left).pack(fill="x", pady=4)
        out = tk.Text(win, font=("Consolas", 9), bg="#fbfbfb")
        btns = ttk.Frame(left)
        btns.pack(fill="x", pady=2)

        def put(text):
            out.delete("1.0", "end")
            out.insert("end", text)

        def show(fn, *a):
            import contextlib
            import io
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    fn(*a)
            except Exception as e:
                buf.write("ОШИБКА: %s" % e)
            put(buf.getvalue().rstrip())

        def show_files():
            con = eng.connect()
            rows = con.execute("SELECT path,size,rev,revdate,author FROM snapshots WHERE model=? "
                               "ORDER BY path", (model,)).fetchall()
            con.close()
            lines = ["ФАЙЛЫ ИЗДЕЛИЯ: %d" % len(rows)]
            for p, sz, r, rd, au in rows:
                lines.append("%s | рев.%s | %s | %s | %.0f КБ"
                             % (p, r or "-", rd or "-", au or "-", (sz or 0) / 1024.0))
            put("\n".join(lines))

        def show_hist():
            """История файла — ОТДЕЛЬНЫМ полноценным окном (столбцы, даты, сортировка, CSV)."""
            con = eng.connect()
            r = con.execute("SELECT path FROM snapshots WHERE model=? ORDER BY path LIMIT 1",
                            (model,)).fetchone()
            con.close()
            if not r:
                put("файл не найден")
                return
            history_window(root, tk, ttk, filedialog,
                           "История файла — %s" % os.path.basename(r[0]),
                           lambda: history_rows_copy_aware(r[0], {"max_size_mb": float(e_max.get() or 0)}),
                           settings=settings, save_settings=save_settings,
                           status=os.path.basename(r[0]))

        def show_derived():
            lines = ["ЗАГОТОВКА / ОТЛИВКА (из чего сделано это изделие):"]
            d = eng.derived_bases(model)
            for b, k in d:
                lines.append("   ◄ %s: %s" % (_kind(k), b))
            if not d:
                lines.append("   —")
            con = eng.connect()
            rows = con.execute("SELECT child, kind FROM derived WHERE base=? OR base=?",
                               (model, eng.stem(model))).fetchall()
            con.close()
            lines.append("")
            lines.append("ИЗ ЭТОГО СДЕЛАНО (производные):")
            for c, k in rows:
                lines.append("   ► %s (%s)" % (c, _kind(k or "")))
            if not rows:
                lines.append("   —")
            put("\n".join(lines))

        ttk.Button(btns, text="История файла (окно)", command=show_hist).pack(fill="x", pady=2)
        ttk.Button(btns, text="Сборки, куда входит",
                   command=lambda: show(eng.do_tree_up, model, 5)).pack(fill="x", pady=2)
        ttk.Button(btns, text="Состав (вниз)",
                   command=lambda: show(eng.do_tree, model, 5)).pack(fill="x", pady=2)
        ttk.Button(btns, text="Заготовка / отливка", command=show_derived).pack(fill="x", pady=2)
        ttk.Button(btns, text="Файлы изделия", command=show_files).pack(fill="x", pady=2)
        out.pack(side="left", fill="both", expand=True, padx=(8, 8), pady=8)
        show_files()

    _plm_extra = {"nb": nb, "tab_tree": tab_tree, "tview": tview, "tfilter_entry": e_tfilter,
                  "tmode": tmode, "fill_tree_view": fill_tree_view, "expand_all": expand_all,
                  "open_detail": open_detail, "engine": eng}   # для самопроверки
    fill_tree_view()                       # сразу показать верхние папки базы

    # нижнее дерево производства живёт ВНЕ вкладок (полоса lpane прижата к низу окна)
    flt = ttk.Frame(tab_table, padding=(6, 4))
    flt.pack(fill="x")
    ttk.Label(flt, text="Фильтр:").pack(side="left")
    e_filter = ttk.Entry(flt, width=44)
    e_filter.pack(side="left", padx=4)
    ttk.Label(flt, text="часть текста; пусто — показать всё").pack(side="left")
    ttk.Button(flt, text="Сбросить", command=lambda: (e_filter.delete(0, "end"), redraw())).pack(side="left", padx=8)
    e_filter.bind("<KeyRelease>", lambda e: debounce(redraw))

    cols = list(settings.get("columns", DEFAULT_SETTINGS["columns"]))
    if "Версий" not in cols:
        cols.append("Версий")
    if "Файл" in cols:
        cols = ["Файл"] + [c for c in cols if c != "Файл"]
    sort_state = {"col": "Файл", "desc": False}
    rows_all, shown = [], []
    _ROWS = {}                                # uid -> строка: стабильная связь «строка таблицы ↔ данные»
    _SEQ = {"n": 0}

    def row_uid(r):
        """Постоянный id строки: не зависит от сортировки и фильтра (лечит «внизу показано другое»)."""
        u = r.get("_uid")
        if not u:
            _SEQ["n"] += 1
            u = r["_uid"] = "r%d" % _SEQ["n"]
        _ROWS[u] = r
        return u

    body = ttk.Frame(tab_table)
    body.pack(fill="both", expand=True, padx=6, pady=(0, 6))
    body.rowconfigure(0, weight=1)
    body.columnconfigure(0, weight=1)

    def make_tree():
        tv = ttk.Treeview(body, columns=cols, show="headings", height=12)
        for c in cols:
            tv.heading(c, text=c, command=lambda c=c: set_sort(c))
            tv.column(c, width=COLS_WIDTH.get(c, 108), anchor="w")
        return tv

    tree = make_tree()
    vsb = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
    hsb = ttk.Scrollbar(body, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
    tree.grid(row=0, column=0, sticky="nsew")
    vsb.grid(row=0, column=1, sticky="ns")
    hsb.grid(row=1, column=0, sticky="ew")
    tree.bind("<Double-1>", lambda e: show_history())

    # --- ОНЛАЙН: внизу сразу строится дерево производства по выбранной строке ---
    # 08.10.2026: общая кнопка НАД нижним окном — вернуть предмет к строке, выбранной в ВЕРХНЕМ окне
    ltopbar = ttk.Frame(lpane)
    ltopbar.pack(fill="x")
    ttk.Button(ltopbar, text="Вернуться к выбранному (строка сверху)",
               command=lambda: _return_to_pick()).pack(side="left")
    # V83: история переходов ← → + поле «перейти к модели» (Enter = переход)
    btn_back = ttk.Button(ltopbar, text="← Назад", width=9,
                          command=lambda: _nav_back())
    btn_back.pack(side="left", padx=(6, 0))
    btn_fwd = ttk.Button(ltopbar, text="Вперёд →", width=9,
                         command=lambda: _nav_fwd())
    btn_fwd.pack(side="left")
    ttk.Label(ltopbar, text="Перейти к модели:").pack(side="left", padx=(12, 2))
    e_goto = ttk.Entry(ltopbar, width=22)
    e_goto.pack(side="left")
    ttk.Button(ltopbar, text="Перейти",
               command=lambda: _goto_entry()).pack(side="left", padx=(4, 0))
    e_goto.bind("<Return>", lambda ev: _goto_entry())
    ttk.Button(ltopbar, text="Родословная", width=11,           # V87: отдельное окно родословной
               command=lambda: _genealogy_open()).pack(side="left", padx=(8, 0))
    ttk.Button(ltopbar, text="PDM-Консоль", width=12,          # V100: HTML-граф в браузере
               command=lambda: _pdm_console()).pack(side="left", padx=(4, 0))
    lsubj = ttk.Label(ltopbar, text="", foreground="#555")
    lsubj.pack(side="left", padx=8)
    lnb = ttk.Notebook(lpane)                  # НИЖНЕЕ окно — ноутбук со своими режимами-вкладками
    lnb.pack(fill="both", expand=True)
    liv = ttk.Frame(lnb, padding=4)
    lnb.add(liv, text=" Родословная ")
    lsum = ttk.Label(liv, text="выбери изделие в ЛЮБОЙ вкладке сверху — покажу родословную: "
                               "откуда пришло · это изделие · что сделано из него · куда входит")
    lsum.pack(anchor="w")
    LTCOLS = ("Тип", "Изделие/файл", "Обозначение", "Наименование", "Кол-во")
    ltv = ttk.Treeview(liv, columns=LTCOLS, show="tree headings", height=8)
    ltv.heading("#0", text="дерево")
    ltv.column("#0", width=320, anchor="w")
    for c in LTCOLS:
        ltv.heading(c, text=c)
        ltv.column(c, width=150 if c != "Кол-во" else 70, anchor="w")
    lvs = ttk.Scrollbar(liv, orient="vertical", command=ltv.yview)
    ltv.configure(yscrollcommand=lvs.set)
    ltv.pack(side="left", fill="both", expand=True)
    lvs.pack(side="left", fill="y")
    ltv.bind("<<TreeviewOpen>>", lambda ev: ltv_open())

    llinks = ttk.Frame(lnb, padding=4)         # вторая вкладка нижнего окна — «Дерево связей»
    lnb.add(llinks, text=" Дерево связей ")
    lsum2 = ttk.Label(llinks, text="выбери что-либо в ЛЮБОЙ вкладке сверху — связи построятся сами")
    lsum2.pack(anchor="w")
    lbox = ttk.Frame(llinks)
    lbox.pack(fill="both", expand=True)
    ltv2 = ttk.Treeview(lbox, columns=LTCOLS, show="tree headings", height=8)
    ltv2.heading("#0", text="связи   ▲ вверх / ▼ вниз")
    ltv2.column("#0", width=320, anchor="w")
    for c in LTCOLS:
        ltv2.heading(c, text=c)
        ltv2.column(c, width=150 if c != "Кол-во" else 70, anchor="w")
    lvs2 = ttk.Scrollbar(lbox, orient="vertical", command=ltv2.yview)
    ltv2.configure(yscrollcommand=lvs2.set)
    ltv2.pack(side="left", fill="both", expand=True)
    lvs2.pack(side="left", fill="y")
    ltv2.bind("<<TreeviewOpen>>", lambda ev: ltv2_open())
    # 08.10.2026: ДВОЙНОЙ клик по узлу нижнего дерева = нижнее окно перестраивается на эту деталь
    ltv.bind("<Double-1>", lambda ev: _goto_node(ltv, _LTREE, ev))
    ltv2.bind("<Double-1>", lambda ev: _goto_node(ltv2, _LLINKS, ev))
    lout = tk.Text(llinks, height=4, font=("Consolas", 9), bg="#fbfbfb")   # вывод кнопок (перенесено из «Дерева»)
    lout.pack(fill="x")

    # ==== 07.10.2026: вкладка «Дерево текстом (вверх+вниз)» — ПОЛНОЕ ASCII-дерево производства ====
    ltext = ttk.Frame(lnb, padding=4)
    ltext_sum = ttk.Label(ltext, text="выбери изделие — покажу ПОЛНОЕ дерево: состав вниз и входимость вверх")
    ltext_sum.pack(anchor="w")
    ltctl = ttk.Frame(ltext)                       # 07.10.2026: раскрытие дерева
    ltctl.pack(anchor="w", pady=2)
    ttk.Label(ltctl, text="Глубина:").pack(side="left")
    lt_depth = ttk.Spinbox(ltctl, from_=1, to=25, width=4)
    lt_depth.set(6)
    lt_depth.pack(side="left", padx=(2, 8))
    lt_int = ttk.Checkbutton(ltctl, text="внутренние коды Creo")
    lt_int.pack(side="left", padx=(0, 8))

    def lt_apply():
        _last["lt_depth"] = int(lt_depth.get() or 6)
        _last["lt_int"] = bool(lt_int.instate(["selected"]))
        _text_tree_show()

    ttk.Button(ltctl, text="Обновить", command=lt_apply).pack(side="left")
    ttk.Label(ltctl, text="← ДВОЙНОЙ клик по изделию = нижнее окно переходит на него; по «… ещё N» — весь список",
              foreground="#666").pack(side="left", padx=6)
    ltbox = ttk.Frame(ltext)
    ltbox.pack(fill="both", expand=True)
    ltree = tk.Text(ltbox, font=("Consolas", 9), wrap="none", bg="#fbfbfb")
    ltv_s = ttk.Scrollbar(ltbox, orient="vertical", command=ltree.yview)
    lth_s = ttk.Scrollbar(ltbox, orient="horizontal", command=ltree.xview)
    ltree.configure(yscrollcommand=ltv_s.set, xscrollcommand=lth_s.set)
    ltv_s.pack(side="right", fill="y")
    lth_s.pack(side="bottom", fill="x")
    ltree.pack(side="left", fill="both", expand=True)

    # ==== 07.10.2026: вкладка «История файла» — ВСЯ история правок по ВСЕМ файлам изделия ====
    lhist = ttk.Frame(lnb, padding=4)
    lhist_sum = ttk.Label(lhist, text="выбери изделие — покажу ВСЮ историю его файлов: "
                                      "ревизия, дата, кто, компьютер, версия Creo, что изменено")
    lhist_sum.pack(anchor="w")
    var_hide = tk.BooleanVar(value=False)      # 07.10.2026: скрыть унаследованные (перенесённые из исходной)
    ttk.Checkbutton(lhist, text="скрыть унаследованные (перенесённые при копировании)",
                    variable=var_hide, command=lambda: _hist_show()).pack(anchor="w")
    var_hist_all = tk.BooleanVar(value=False)  # по всему изделию (prt+asm+drw)
    ttk.Checkbutton(lhist, text="по всему изделию (prt+asm+drw)",
                    variable=var_hist_all, command=lambda: _hist_show()).pack(anchor="w")
    var_hist_ext = tk.StringVar(value=".prt")  # тип файла по умолчанию (если не «по всему изделию»)
    for _ext in (".prt", ".asm", ".drw"):
        ttk.Radiobutton(lhist, text=_ext, variable=var_hist_ext, value=_ext,
                        command=lambda: _hist_show()).pack(anchor="w")
    HCOLS = ("Файл", "Ревизия", "Дата", "Пользователь", "Компьютер", "Версия Creo", "Что изменено")
    hbox = ttk.Frame(lhist)
    hbox.pack(fill="both", expand=True)
    ltv_h = ttk.Treeview(hbox, columns=HCOLS, show="headings", height=8)
    ltv_h.tag_configure("inh", foreground="#8a8a8a")   # унаследованные записи — серым
    for _c in HCOLS:
        ltv_h.heading(_c, text=_c)
        ltv_h.column(_c, width=320 if _c == "Что изменено" else 118, anchor="w")
    hvs = ttk.Scrollbar(hbox, orient="vertical", command=ltv_h.yview)
    hhs = ttk.Scrollbar(hbox, orient="horizontal", command=ltv_h.xview)
    ltv_h.configure(yscrollcommand=hvs.set, xscrollcommand=hhs.set)
    hbox.rowconfigure(0, weight=1)
    hbox.columnconfigure(0, weight=1)
    ltv_h.grid(row=0, column=0, sticky="nsew")
    hvs.grid(row=0, column=1, sticky="ns")
    hhs.grid(row=1, column=0, sticky="ew")

    # ==== 04.10.2026: вкладка «Свойства детали» — площадь, ТТ, параметры, РАЗМЕРЫ, чертежи ====
    lprop = ttk.Frame(lnb, padding=4)
    lnb.add(lprop, text=" Свойства детали ")
    lnb.add(ltext, text=" Дерево текстом (вверх+вниз) ")   # 4-я вкладка: полное дерево текстом (вверх+вниз)
    lnb.add(lhist, text=" История файла ")                 # 5-я: история правок всех файлов изделия

    # ==== 08.10.2026 (V84) «Обзор» → V88: вкладка перенесена в ВЕРХНЕЕ окно (nb), см. выше ====

    # ==== 09.10.2026 (V85): вкладка «Граф» — карта родословной на canvas (вверх+вниз, клик=переход) ====
    lgr = ttk.Frame(lnb, padding=4)
    lnb.add(lgr, text=" Граф ")                            # 7-я: визуальная карта связей
    grs = ttk.Label(lgr, text="выбери изделие — покажу карту: состав вниз, входимость вверх, из чего сделана")
    grs.pack(anchor="w")
    grctl = ttk.Frame(lgr)
    grctl.pack(anchor="w", pady=2)
    ttk.Button(grctl, text="Обновить", command=lambda: _graph_show(True)).pack(side="left")
    ttk.Label(grctl, text="вниз:").pack(side="left", padx=(8, 2))
    gr_dd = ttk.Spinbox(grctl, from_=1, to=8, width=3)
    try:                                          # 🔴 V211: уровень — из НАСТРОЙКИ «граф: уровней…»
        gr_dd.set(min(8, max(1, int(settings.get("graph_depth", 4) or 4))))
    except Exception:
        gr_dd.set(4)
    gr_dd.pack(side="left")
    ttk.Label(grctl, text="вверх:").pack(side="left", padx=(6, 2))
    gr_du = ttk.Spinbox(grctl, from_=1, to=6, width=3)
    try:
        gr_du.set(min(6, max(1, int(settings.get("graph_depth", 3) or 3))))
    except Exception:
        gr_du.set(3)
    gr_du.pack(side="left")
    ttk.Button(grctl, text="+", width=3, command=lambda: _graph_zoom(1.2)).pack(side="left", padx=(8, 0))
    ttk.Button(grctl, text="−", width=3, command=lambda: _graph_zoom(1 / 1.2)).pack(side="left")
    ttk.Label(grctl, text=" ← ДВОЙНОЙ клик по узлу = перейти на него; колесо = зум; тянуть — за пустое место",
              foreground="#666").pack(side="left", padx=6)
    grbox = ttk.Frame(lgr)
    grbox.pack(fill="both", expand=True)
    gr_canvas = tk.Canvas(grbox, bg="#fbfbfb", highlightthickness=0)
    gr_ys = ttk.Scrollbar(grbox, orient="vertical", command=gr_canvas.yview)
    gr_xs = ttk.Scrollbar(grbox, orient="horizontal", command=gr_canvas.xview)
    gr_canvas.configure(yscrollcommand=gr_ys.set, xscrollcommand=gr_xs.set)
    gr_ys.pack(side="right", fill="y")
    gr_xs.pack(side="bottom", fill="x")
    gr_canvas.pack(side="left", fill="both", expand=True)

    # ==== V94: вкладка «Роза» — sunburst родословной ПРЯМО в нижнем окне (7-я; бывш. отдельное окно) ====
    lroz = ttk.Frame(lnb, padding=4)
    lnb.add(lroz, text=" Роза ")
    rz_sum = ttk.Label(lroz, text="выбери изделие в ЛЮБОЙ вкладке сверху — построю «Розу»: "
                                  "справа состав вниз, слева входимость вверх")
    rz_sum.pack(anchor="w")
    rzctl = ttk.Frame(lroz)
    rzctl.pack(anchor="w", pady=2)
    ttk.Button(rzctl, text="Обновить",
               command=lambda: _roza_show(_last.get("model") or "", force=True)).pack(side="left")
    ttk.Button(rzctl, text="−", width=2,
               command=lambda: _roza_zoom(1 / 1.25)).pack(side="left", padx=(6, 0))
    ttk.Button(rzctl, text="+", width=2, command=lambda: _roza_zoom(1.25)).pack(side="left")
    ttk.Label(rzctl, text="вниз:").pack(side="left", padx=(10, 2))
    rz_dd = ttk.Spinbox(rzctl, from_=1, to=3, width=3,
                        command=lambda: _roza_show(_last.get("model") or "", force=True))
    rz_dd.set(2)
    rz_dd.pack(side="left")
    ttk.Label(rzctl, text="вверх:").pack(side="left", padx=(6, 2))
    rz_du = ttk.Spinbox(rzctl, from_=1, to=3, width=3,
                        command=lambda: _roza_show(_last.get("model") or "", force=True))
    rz_du.set(2)
    rz_du.pack(side="left")
    ttk.Label(rzctl, text="колесо = прокрутка/масштаб · тянуть = двигать · клик по дуге = перейти",
              foreground="#666").pack(side="left", padx=8)
    rzbox = ttk.Frame(lroz)
    rzbox.pack(fill="both", expand=True)
    rzbox.rowconfigure(0, weight=1)
    rzbox.columnconfigure(0, weight=1)
    rz_canvas = tk.Canvas(rzbox, bg="#fbfbfb", highlightthickness=0)
    rz_ys = ttk.Scrollbar(rzbox, orient="vertical", command=rz_canvas.yview)
    rz_xs = ttk.Scrollbar(rzbox, orient="horizontal", command=rz_canvas.xview)
    rz_canvas.configure(yscrollcommand=rz_ys.set, xscrollcommand=rz_xs.set)
    rz_canvas.grid(row=0, column=0, sticky="nsew")
    rz_ys.grid(row=0, column=1, sticky="ns")
    rz_xs.grid(row=1, column=0, sticky="ew")
    ttk.Label(lroz, text="легенда: ▼ состав (зелёные) · входимость (голубые) · MFG оранжевые · "
                         "заготовка — коричневый пунктир · серые — прочие (лимит)",
              foreground="#555").pack(anchor="w", pady=(2, 0))
    rz_canvas.bind("<Button-1>", lambda ev: _roza_press(ev))
    rz_canvas.bind("<B1-Motion>", lambda ev: _roza_drag(ev))
    rz_canvas.bind("<ButtonRelease-1>", lambda ev: _roza_release(ev))
    rz_canvas.bind("<MouseWheel>", lambda ev: _roza_wheel(ev))

    lpsum = ttk.Label(lprop, text="выбери изделие — покажу площадь, техтребования, "
                                   "числовые параметры, РАЗМЕРЫ и связанные чертежи")
    lpsum.pack(anchor="w")
    pbox = ttk.Frame(lprop)
    pbox.pack(fill="both", expand=True)
    PROPCOLS = ("Показатель", "Значение")
    ptv = ttk.Treeview(pbox, columns=PROPCOLS, show="headings", height=8)
    ptv.heading("Показатель", text="Показатель")
    ptv.heading("Значение", text="Значение")
    ptv.column("Показатель", width=250, anchor="w")
    ptv.column("Значение", width=620, anchor="w")
    pvs = ttk.Scrollbar(pbox, orient="vertical", command=ptv.yview)
    ptv.configure(yscrollcommand=pvs.set)
    ptv.pack(side="left", fill="both", expand=True)
    pvs.pack(side="left", fill="y")

    def _fmt(x):
        """Число — без хвостовых нулей; строка — как есть."""
        if isinstance(x, float):
            return ("%.2f" % x).rstrip("0").rstrip(".")
        return x

    def _prop_show(model):
        """Показать сводные свойства изделия — ТОЛЬКО ИЗ БАЗЫ (закон: файлы Creo читает сканер).

        🔴 ЗАКОН (слово владельца, 04.11.2026): «ЧИТАЕТ Файлы крео ТОЛЬКО ПЛМсканер и только он
        один! … ОКНО ОСНОВНОЙ ПРОГРАММЫ должны читать только одну базу, если нужен кеш — пожалуйста».
        РАНЬШЕ здесь было `read_bytes(path, 0)` — окно открывало файл Creo (нарушение закона).
        ТЕПЕРЬ: объём/площадь — из `snapshots`/`mass_props`, параметры — `model_params`,
        семейство — `model_family`. Скан уже собрал всё это в базу.
        """
        ptv.delete(*ptv.get_children())
        model = eng.stem(model or "")
        if not model:
            lpsum.config(text="выбери изделие — покажу объём, площадь, параметры, "
                               "размеры и связанные чертежи (ВСЁ ИЗ БАЗЫ)")
            return
        # путь берём из базы (активной), последняя версия изделия
        path = latest_path(model)
        if not path:
            lpsum.config(text="в базе нет ни одного файла изделия: %s" % model)
            return
        if not os.path.isfile(path):
            lpsum.config(text="файл указан в базе, но отсутствует на диске: %s" % path)
            return

        def add(k, v, bold=False):
            ptv.insert("", "end", values=(k, v),
                       tags=("hdr",) if bold else ())

        add("Файл", os.path.basename(path), True)
        add("Полный путь", path)
        # ── ОБЪЁМ/ПЛОЩАДЬ — ИЗ БАЗЫ (прямой SQL: `mass_props` → резерв `snapshots`) ─────────
        # ⚠️ ГРАБЛЯ (§scope): НЕ звать несуществующие `eng.model_mass_props`/`snapshot_of` —
        # таких функций нет. Пишем SQL к активной базе.
        _vol = _surf = None
        _con = None
        try:
            _con = eng.connect()
            row = _con.execute(
                "SELECT volume, surfarea FROM mass_props WHERE path=? "
                "AND (volume IS NOT NULL OR surfarea IS NOT NULL) LIMIT 1", (path,)).fetchone()
            if row:
                _vol, _surf = row[0], row[1]
            if _vol is None:
                row = _con.execute("SELECT volume FROM snapshots WHERE path=? LIMIT 1",
                                   (path,)).fetchone()
                _vol = row[0] if row else None
        except Exception as exc:               # noqa: BLE001 — plm-5: тихий пропуск → журнал
            log_line("toolwin volume_read: %s" % exc, "WARN")
        finally:
            try:
                if _con is not None:
                    _con.close()
            except Exception:           # noqa: BLE001
                pass
        add("Объём, мм³", _fmt(_vol) if _vol else "— нет в базе (нужен скан)")
        add("Площадь поверхности, мм²", _fmt(_surf) if _surf else "— нет в базе (нужен скан)")
        add("Габарит, мм", "— из базы (матрицы): см. вкладку «Матрицы»")
        add("Технические требования", "— из базы: параметры ниже")
        # ── ПАРАМЕТРЫ ИЗ БАЗЫ ──────────────────────────────────────────────────────────────
        try:
            _allp = eng.model_params(path)
        except Exception:               # noqa: BLE001
            _allp = []
        nums = []
        for _row in _allp:
            try:
                _pn, _pt, _pv = _row[0], _row[1], _row[2]
            except (TypeError, IndexError, KeyError):
                continue
            try:
                nums.append((_pn, float(str(_pv).replace(",", "."))))
            except (TypeError, ValueError):
                continue
        nums.sort(key=lambda kv: kv[0])
        add("Числовых параметров (из базы)", str(len(nums)))
        for k, val in nums[:60]:
            add("   " + k, _fmt(val))
        # ── V125: ВСЕ ПАРАМЕТРЫ «КАК В CREO» + ТАБЛИЦА СЕМЕЙСТВА ──────────────────────────
        # Владелец: «все же что за ПЛМ, которая хранит не все параметры?»; «хранить как все
        # параметры детали, так и все параметры исполнения, тогда связи будут реальные и
        # выводиться будут без плясок». Показываем ВСЁ: имя · тип · значение.
        # V132: параметры с УЧЁТОМ НАСТРОЕК (владелец: «настройки вывода параметров в строку +
        # под каждый столб, и склейка»). Те же настройки, что на HTML-странице — ОДИН реестр:
        #   param_layout — "row": одной строкой через разделитель; "col": таблицей (имя → значение);
        #   param_glue   — разделитель для "row";  param_max — сколько показывать (0 = все);
        #   param_pick   — показывать только перечисленные (пусто = все).
        try:
            _cp = eng.model_params(path)
        except Exception:              # noqa: BLE001
            _cp = []
        _pick = [x.strip().lower() for x in (settings.get("param_pick") or []) if str(x).strip()]
        if _pick:
            _cp = [t for t in _cp if str(t[0]).lower() in _pick]
        _pmax = int(settings.get("param_max") or 0)
        _total = len(_cp)
        if _pmax > 0:
            _cp = _cp[:_pmax]
        _lay = str(settings.get("param_layout") or "col").lower()
        add("Параметров (как в Creo)", "%d%s" % (
            _total, ("  ·  показано %d (настройка «не больше»)" % len(_cp))
            if _total > len(_cp) else "") if _cp else
            "— нет (база без параметров: нужен скан)")
        if _cp and _lay == "row":
            # «в строку»: одна строка, параметры через разделитель (склейка)
            _glue = settings.get("param_glue")
            if _glue is None:
                _glue = " · "
            add("   (одной строкой)", str(_glue).join(
                "%s=%s" % (_pn, _fmt(_pv) if isinstance(_pv, (int, float)) else _pv)
                for _pn, _pt, _pv in _cp))
        else:
            for _pn, _pt, _pv in _cp[:200]:
                add("   %s  [%s]" % (_pn, _pt), _pv)
            if len(_cp) > 200:
                add("   …", "ещё %d параметров" % (len(_cp) - 200))
        # ТАБЛИЦА СЕМЕЙСТВА: генерик ↔ исполнения (обе стороны, с УРОВНЯМИ)
        try:
            _fam = eng.model_family(model)
        except Exception:              # noqa: BLE001
            _fam = {"children": [], "parent": ""}
        if _fam.get("parent"):
            add("Исполнение от (генерик)", _fam["parent"])
        _kids = _fam.get("children") or []
        if _kids:
            add("Исполнений в семействе", str(len(_kids)))
            for _i, _par in _kids[:60]:
                add("   " + _i, ("родитель: " + _par) if _par and _par != model else "")
            if len(_kids) > 60:
                add("   …", "ещё %d исполнений" % (len(_kids) - 60))
        # ── V126: КТО И КОГДА ПРАВИЛ (компьютер + юзер + версия Creo) ──────────────────────
        # Владелец: «+ что когда правилось и кем (имя компьютера + юзер)».
        try:
            _who = eng.who_edited(model)
        except Exception:              # noqa: BLE001
            _who = []
        if _who:
            add("КТО ПРАВИЛ (компьютер)", "записей · последняя дата")
            for _c, _n, _d in _who:
                add("   " + _c, "%d · %s" % (_n, _d))
        try:
            _hist = eng.model_history(model, limit=40)
        except Exception:              # noqa: BLE001
            _hist = []
        if _hist:
            add("Последние правки (кто/когда)", "компьютер · версия Creo · rev")
            for _x in _hist[:25]:
                add("   " + (_x["ts"] or "—"),
                    "%s · %s%s" % (_x["computer"] or "—", _x["creo"] or "—",
                                   (" · rev " + _x["rev"]) if _x["rev"] else ""))
        # ── V127: ЗДОРОВЬЕ ФАЙЛА (регенерация, неактивная геометрия) ───────────────────────
        # Владелец: «Нужно знать историю и ЗДОРОВЬЕ файлов крео».
        try:
            _hl = eng.model_health(model)
        except Exception:              # noqa: BLE001
            _hl = {}
        if _hl:
            _rg = _hl.get("regen") or "—"
            add("ЗДОРОВЬЕ: регенерация", _rg)
            add("   статус (reg_status)", _hl.get("reg_status") or "—")
            add("   неактивной геометрии", str(_hl.get("inactive") or 0))
            if _hl.get("geom_rev"):
                add("   ревизия геометрии", _hl["geom_rev"])
        # 06.10.2026: размеры/история детали — ТОЛЬКО из БД (archive_dims/archive_history, ниже);
        # чтение read_* из файла Creo через `raw` убрано: окно должно читать только базу
        # (закон владельца 04.11.2026) и не должно падать с NameError на неопределённой `raw`.
        dims_db, hist_db = archive_dims(model)
        if dims_db:
            add("Размеров в архиве (база)", str(len(dims_db)))
        if hist_db:
            add("История размеров (база)", "%d записей" % len(hist_db))
            for (dt, dm, ov, nv, kd) in hist_db[:40]:
                add("   %s %s" % (dt, dm),
                    "%s → %s  (%s)" % (ov or "—", nv or "", kd or ""))
        # 06.10.2026 (V43): ИСТОРИЯ по АРХИВНЫМ СРЕЗАМ — «боевая информация» из собранных баз
        snaps_db, chg_db = archive_history(model)
        if snaps_db:
            add("АРХИВ: срезов изделия", "%d (от %s до %s)"
                % (len(snaps_db), snaps_db[0][0], snaps_db[-1][0]))
            for (dt, k, mv, rev, au, cr) in snaps_db[:40]:
                add("   срез %s" % dt,
                    "файлов %s · объём %s · рев. %s · автор %s · Creo %s"
                    % (k, _vol_str(mv) if mv else "—", rev or "—", au or "—", cr or "—"))
        else:
            add("АРХИВ: срезы изделия", "— нет (архив не слит в базу)")
        if chg_db:
            add("АРХИВ: правок изделия", str(len(chg_db)))
            for (ts, d) in chg_db[:40]:
                add("   %s" % (ts or "?"), (d or "")[:120])
        # «Показывает модели (если это чертёж)» — чертежи читаются сканером в базу;
        # здесь выводим только сводку из базы, без чтения файла Creo (raw).
        lpsum.config(text="%s — свойства из БАЗЫ (площадь, ТТ, параметры, размеры, архив)"
                          "размеры, чертежи)" % model)

    def _live_vals(m, i, qty=""):
        role = (i[5] or "") if len(i) > 5 else ""
        # V111: тип с разделением сборки и мануфактуринга (было «оснастка/изделие/деталь»).
        return (_win_kind(m, role, i), m, i[0] or "", i[1] or "", qty)

    _LTREE = {}
    _LLINKS = {}                               # узел нижнего «дерева связей» -> (модель, режим down/up)

    def _branch_updown(node, model):
        """Ветка изделия в нижнем окне — тот же строитель, что и во вкладке «Дерево»."""
        return _fill_node(ltv, node, model, with_up=True)

    def _ltv_model(node):
        """Модель узла нижнего дерева (если узел — изделие)."""
        return _LTREE.get(node, "")

    def ltv_open(event=None):
        node = ltv.focus()
        model = _ltv_model(node)
        if not model:
            return
        kids = ltv.get_children(node)
        if kids and ltv.item(kids[0], "text") == "загрузка…":
            ltv.delete(*kids)
            _fill_node(ltv, node, model, with_up=True)      # тот же строитель, что и во вкладке «Дерево»

    _PLM = {"data": None}

    def _plm_data_ref():
        if _PLM["data"] is None:
            _PLM["data"] = eng.plm_tree_data()
        return _PLM["data"]

    def live_auto():
        """ОНЛАЙН: нижнее дерево ПЛМ строится САМО — при открытии, после фильтра и после скана."""
        ltv.delete(*ltv.get_children())
        _LTREE.clear()
        pat = e_filter.get().strip()
        if pat:                                   # фильтр — деревья по найденным во ВСЕЙ базе
            rows = list(shown) if shown else db_search_rows(pat.split(), 25)[0]
            shown = 0
            for r in rows[:25]:
                m = eng.stem(os.path.basename(r.get("_path") or ""))
                if not m:
                    continue
                rn = ltv.insert("", "end", open=False, text=m, values=_live_vals(
                    m, eng.models_info([m]).get(m, ("", "", "", 0, "", "", 0, 0))))
                _LTREE[rn] = m
                _branch_updown(rn, m)
                shown += 1
            lsum.config(text="онлайн по фильтру: совпадений %d → деревьев %d" % (len(rows), shown))
            return
        tops, children, info, derived = _plm_data_ref()
        rn = ltv.insert("", "end", open=True,
                        text="ВСЁ ПРОИЗВОДСТВО (ПЛМ) — верхних сборок %d" % len(tops),
                        values=("корень", "", "", "", ""))
        for m in tops:
            n = ltv.insert(rn, "end", text=m,
                           values=_live_vals(m, info.get(m, ("", "", "", 0, "", "", 0, 0))))
            _LTREE[n] = m
            ltv.insert(n, "end", text="загрузка…")
        lsum.config(text="дерево ПЛМ: верхних сборок %d · раскрывай узлы (состав / заготовка-отливка) — строится само"
                    % len(tops))

    _last = {"model": ""}                      # выбранная модель — общая для обеих вкладок низа

    def _prod_show(model):
        """Вкладка «Дерево производства»: состав вниз + заготовка/отливка + входимость вверх."""
        ltv.delete(*ltv.get_children())
        _LTREE.clear()
        info = eng.models_info([model]).get(model, ("", "", "", 0, "", "", 0, 0))
        rn = ltv.insert("", "end", open=True, text=model, values=_live_vals(model, info))
        _LTREE[rn] = model                           # V81: корень «Родословной» тоже кликабелен
        der, ups, dn = _branch_updown(rn, model)
        try:
            ltv.yview_moveto(0)                 # показать начало дерева
            ltv.see(rn)
        except Exception:
            pass
        lsum.config(text="родословная «%s»: состав %d · входит в сборок %d (все уровни) · заготовок/отливок %d"
                    % (model, dn, ups, der))

    def _links_show(model):
        """Вкладка «Дерево связей»: ▲ вверх — где используется; ▼ вниз — состав + ИСПОЛНЕНИЯ +
        отражения + наследование.

        V134 (владелец: «не показывает связи исполнений; сами исполнения как и где должны
        выводиться?»): ИСПОЛНЕНИЯ (таблица семейства) выведены ОТДЕЛЬНЫМ разделом «◆ исполнения»
        — раньше они были свалены в «состав» и выглядели как 1375 обычных деталей. Теперь видно
        сразу: генерик → его исполнения, отдельно от физического состава сборки.
        """
        ltv2.delete(*ltv2.get_children())
        _LLINKS.clear()
        kids = eng.plm_children(model)               # состав БЕЗ исполнений (V134)
        try:
            inst = eng.plm_instances(model)          # ◆ исполнения генерика (V134)
        except Exception:
            inst = []
        refl = eng.derived_children(model)
        bases = eng.derived_bases(model)
        up = eng.plm_up_data(model, 8)
        rel = {model} | {c for c, _ in kids} | {c for c, _ in refl} | {b for b, _ in bases if b}
        for v in up.values():
            rel |= {x[0] for x in v}
        info = eng.models_info(list(rel))

        def iv(m, q=""):
            return _live_vals(m, info.get(m, ("", "", "", 0, "", "", 0, 0)), q)

        rn = ltv2.insert("", "end", open=True, text=model, values=iv(model))
        _LLINKS[rn] = (model, "down")                # V81: корень «Дерева связей» тоже кликабелен

        # ▼ вниз — СОСТАВ (ленивая загрузка уровней)
        dn = ltv2.insert(rn, "end", open=False, text="▼ состав (вниз)")
        if not kids:
            ltv2.insert(dn, "end", text="— в базе нет состава")
        for c, q in kids:
            nn = ltv2.insert(dn, "end", text="%s  x%d" % (c, q), values=iv(c, "x%d" % q))
            _LLINKS[nn] = (c, "down")
            ltv2.insert(nn, "end", text="загрузка…")

        # ◆ ИСПОЛНЕНИЯ (таблица семейства) — ОТДЕЛЬНО от состава (V134).
        # Владелец: «исполнения могут иметь СВОИ параметры, управляемые уравнениями или таблицей
        # семейства». Показываем их своим разделом: генерик → его исполнения (DIN912 → 1375).
        ins = ltv2.insert(rn, "end", open=False, text="◆ исполнения (таблица семейства): %d" % len(inst))
        if not inst:
            ltv2.insert(ins, "end", text="— эта модель не генерик (исполнений нет)")
        for c, q in inst:
            nn = ltv2.insert(ins, "end", text="◆ %s" % c, values=iv(c, "исп."))
            _LLINKS[nn] = (c, "down")
            ltv2.insert(nn, "end", text="загрузка…")

        # ▼ вниз — ОТРАЖЕНИЯ (кто сделан ИЗ этой модели) — она для них «пересохранён источник»
        ref = ltv2.insert(rn, "end", open=bool(refl), text="▼ из неё пересохранено (отражения): %d" % len(refl))
        if not refl:
            ltv2.insert(ref, "end", text="— обратных связей нет")
        for c, k in refl:
            kd = {"наследование": "заготовка", "производная": "отливка"}.get(k, "заготовка/отливка")
            ltv2.insert(ref, "end", text="%s: %s" % (kd, c), values=("отражение", c, "", "", ""))

        # ▼ вниз — НАСЛЕДОВАННАЯ ГЕОМЕТРИЯ (заготовки/отливки этой модели) — она ПЕРЕСОХРАНЕНА ИЗ них
        inh = ltv2.insert(rn, "end", open=bool(bases),
                          text="▼ она пересохранена из (заготовка/отливка): %d" % len(bases))
        if not bases:
            ltv2.insert(inh, "end", text="— наследования нет")
        for b, k in bases:
            kd = {"наследование": "заготовка", "производная": "отливка",
                  "hash": "заготовка/отливка"}.get(k, "заготовка/отливка")
            ltv2.insert(inh, "end", text="◄ %s: %s" % (kd, b or "имя не найдено (в файле только код)"),
                        values=(kd, b or "—", "", "", ""))

        # ▲ вверх — ГДЕ ИСПОЛЬЗУЕТСЯ (все сборки, все уровни)
        n_up = len(up)
        un = ltv2.insert(rn, "end", open=True, text="▲ где используется (вверх): сборок в цепочке %d" % n_up)
        if not up:
            ltv2.insert(un, "end", text="— ни в одну сборку не входит (верхнее изделие)")
        else:
            _fill_up(un, model, up, info, 1, frozenset((model,)), 400, [0])

        try:
            ltv2.yview_moveto(0)
            ltv2.see(rn)
        except Exception:
            pass
        lsum2.config(text="связи: %s — состав %d · ИСПОЛНЕНИЙ %d · из неё пересохранено %d · "
                          "пересохранена из %d · сборок вверх %d"
                     % (model, len(kids), len(inst), len(refl), len(bases), n_up))

    def _fill_up(parent_node, model, up, info, depth, seen, max_nodes=400, count=None):
        """Ветка «где используется»: рекурсивно по карте plm_up_data (все сборки, все уровни).
        max_nodes — жёсткий лимит узлов ветки, защита от комбинаторного взрыва на больших сборках."""
        if count is not None and count[0] >= max_nodes:
            return
        for p, q in up.get(model, []):
            if p in seen:
                continue
            nn = ltv2.insert(parent_node, "end", text="%s  ↑ x%d" % (p, q),
                             values=_live_vals(p, info.get(p, ("", "", "", 0, "", "", 0, 0)), "x%d" % q))
            _LLINKS[nn] = (p, "up")
            count[0] = count[0] + 1 if count is not None else 0
            if count is not None and count[0] >= max_nodes:
                return
            if depth < 8:
                _fill_up(nn, p, up, info, depth + 1, seen | {p}, max_nodes, count)

    def ltv2_open(event=None):
        """Раскрытие узла «Дерева связей»: ленивая достройка состава/входимости по базе."""
        node = ltv2.focus()
        rec = _LLINKS.get(node)
        if not rec:
            return
        c_model, mode = rec
        kids = ltv2.get_children(node)
        if not (kids and ltv2.item(kids[0], "text") == "загрузка…"):
            return
        ltv2.delete(*kids)
        info = eng.models_info([c_model]).get(c_model, ("", "", "", 0, "", "", 0, 0))
        if mode == "down":
            pairs = [(c, q, "%s  x%d" % (c, q), "x%d" % q) for c, q in eng.plm_children(c_model)]
        else:
            pairs = [(p, q, "%s  ↑ x%d" % (p, q), "↑ x%d" % q) for p, q in eng.plm_parents(c_model)]
        for nm, q, label, qv in pairs:
            nn = ltv2.insert(node, "end", text=label,
                             values=_live_vals(nm, info.get(nm, ("", "", "", 0, "", "", 0, 0)), qv))
            _LLINKS[nn] = (nm, mode)
            ltv2.insert(nn, "end", text="загрузка…")

    def _made_window(mdl):
        """Окно: ВЕСЬ список «кто сделан ИЗ модели» (строка «… ещё N» в дереве)."""
        try:
            rows = eng.made_of_list(mdl, 0)
        except Exception as e:
            _text_window("Сделано из «%s»" % mdl, "ошибка", "не удалось получить список: %s" % e)
            return
        txt = "сделано из «%s» — всего %d\n\n" % (mdl, len(rows))
        for nm, kind, name, vol, rev in rows:
            txt += "%-46s %-13s %s%s%s\n" % (nm, kind,
                                             ("«%s» " % name) if name else "",
                                             ("%.0f мм³ " % vol) if vol else "",
                                             ("rev%s" % rev) if rev else "")
        _text_window("Сделано из «%s»" % mdl, "сделано из «%s» — всего %d" % (mdl, len(rows)), txt)

    _TMAP = {}                              # V82: номер строки Text -> (kind, payload) для кликов

    def _text_line_at(ev):
        """Строка «Дерева текстом» под курсором: (номер, kind, payload) либо None."""
        try:
            ln = int(ltree.index("@%d,%d" % (ev.x, ev.y)).split(".")[0])
        except Exception:
            return None
        rec = _TMAP.get(ln)
        return (ln, rec[0], rec[1]) if rec else None

    def _text_dbl(ev):
        """V82: ОДИН обработчик двойного клика — переход по строке под курсором.

        Раньше tag_bind звался в цикле ПО СТРОКЕ и ЗАМЕНЯЛ сам себя (Tk: без «+» —
        replace), выживала последняя лямбда — клик вёл не туда («не работает»)."""
        rec = _text_line_at(ev)
        if rec:
            if rec[1] == "nd" and rec[2]:
                _goto_model(rec[2])
            return "break"
        return None

    def _text_more(ev):
        """V82: клик по «… ещё N» — окно со ВСЕМ списком (тоже по строке под курсором)."""
        rec = _text_line_at(ev)
        if rec and rec[1] == "more" and rec[2]:
            _made_window(rec[2])
            return "break"
        return None

    def _text_tree_show(model=None):
        """Вкладка «Дерево текстом»: ПОЛНОЕ дерево связей.

        ДВОЙНОЙ клик по ИЗДЕЛИЮ — нижнее окно перестраивается на него (как выбор в верхнем окне).
        Клик по «… ещё сделано из неё: N» — окно со ВСЕМ списком."""
        if model:
            _last["lroot"] = model
        m = _last.get("lroot") or _last.get("model")
        try:
            ltree.configure(state="normal")
            ltree.delete("1.0", "end")
            _TMAP.clear()
            for tg in ("nd", "mr", "hd"):
                ltree.tag_delete(tg)
            # V82: один обработчик на виджет (replace тем же хэндлером безвреден)
            ltree.bind("<Double-1>", _text_dbl)
            ltree.bind("<Button-1>", _text_more)
        except Exception:
            pass
        ltree.tag_configure("nd", foreground="#0a4a8a", underline=True)
        ltree.tag_configure("mr", foreground="#8a4a00", underline=True)
        ltree.tag_configure("hd", foreground="#123", background="#eef3f8")
        try:
            if not m:
                ltree.insert("end", "выбери изделие в ЛЮБОЙ вкладке сверху — покажу полное дерево\n")
                ltext_sum.config(text="выбери изделие — полное дерево: состав + входимость + наследование")
                ltree.configure(state="disabled")
                return
            depth = int(_last.get("lt_depth") or 6)
            internal = bool(_last.get("lt_int"))
            lines = eng.full_tree_lines(m, depth, internal)
            for text, kind, payload in lines:
                start = ltree.index("end-1c")
                ltree.insert("end", text + "\n")
                end = ltree.index("end-1c")
                if kind == "node" and payload:
                    ltree.tag_add("nd", start, end)
                    # V82: вместо tag_bind в цикле (replace) — карта строка->payload;
                    # ключ = строка ПЕРЕД вставкой (start), т.к. end-1c у Tk — «фантомная» следующая строка
                    _TMAP[int(start.split(".")[0])] = ("nd", payload)
                elif kind == "more" and payload:
                    ltree.tag_add("mr", start, end)
                    _TMAP[int(start.split(".")[0])] = ("more", payload)
                elif kind == "head":
                    ltree.tag_add("hd", start, end)
            ltext_sum.config(text="полное дерево: %s (глубина %d) · ДВОЙНОЙ клик по изделию = перейти на него, "
                                  "по «… ещё N» = весь список" % (m, depth))
            ltree.configure(state="disabled")
        except Exception as e:
            try:
                ltree.configure(state="disabled")
            except Exception:
                pass
            ltext_sum.config(text="не удалось построить дерево: %s" % e)

    def _hist_show(model=None):
        """Вкладка «История файла»: ПОЛНАЯ история правок по ВСЕМ файлам изделия.

        История берётся ИЗ САМИХ ФАЙЛОВ (trail Creo). Если изделие — КОПИЯ, Creo перенёс в файл
        историю ИСХОДНОЙ модели: такие записи показываем с именем ИСХОДНОГО файла (серым), а галка
        «скрыть унаследованные» убирает их совсем. Источник берём из файла (`from_mdl_name`).
        """
        m = model or _last.get("model") or ""
        try:
            ltv_h.delete(*ltv_h.get_children())
        except Exception:
            return
        if not m:
            lhist_sum.config(text="выбери изделие в ЛЮБОЙ вкладке сверху — покажу историю его файлов")
            return
        # История конкретного выделенного файла (как и остальные вкладки низа — по выделенному сверху)
        pick_path = _last.get("pick_path") or ""
        pick_ext = _last.get("pick_ext") or ""
        try:
            con = eng.connect()
            paths = [r[0] for r in con.execute("SELECT path FROM snapshots WHERE model=? ORDER BY path",
                                               (eng.stem(m),))]
            con.close()
        except Exception:
            paths = []
        if pick_path:
            paths = [p for p in paths if os.path.normcase(p) == os.path.normcase(pick_path)]
            if not paths:
                lhist_sum.config(text="история файла «%s»: записи не найдены" % os.path.basename(pick_path))
                return
        elif not var_hist_all.get():
            # Фильтрация «История файла»: по умолчанию — конкретный тип (.prt/.asm/.drw);
            # галочка «по всему изделию» показывает все файлы изделия вместе.
            _ext = pick_ext or var_hist_ext.get().lower()
            paths = [p for p in paths if p.lower().endswith(_ext)]
        if not paths:
            lhist_sum.config(text="изделие %s: файлов типа %s в базе нет" % (m,
                                 var_hist_ext.get().upper() if not var_hist_all.get() else "все"))
            return
        hide_inh = bool(var_hide.get())
        src, _sp, src_keys, src_found = copy_source_of(paths, settings)
        total, inh, own_iso = 0, 0, []
        for p in paths:
            try:
                rows = history_rows(p, settings)
            except Exception as ex:
                ltv_h.insert("", "end", values=(os.path.basename(p), "ошибка", str(ex), "", "", "", ""))
                continue
            pbase = os.path.basename(p)
            pstem = eng.stem(pbase)
            own_suffix = pbase[len(pstem):] if pbase.upper().startswith(pstem) else ""
            src_name = (src + own_suffix) if (src and own_suffix) else pbase
            for row in rows:
                total += 1
                own = True
                if src_found:
                    own = ((row.get("Ревизия", ""), row.get("Дата", ""), row.get("Пользователь", ""))
                           not in src_keys)
                if not own:
                    inh += 1
                    if hide_inh:
                        continue
                fname = row.get("Файл", "") if own else src_name
                item = ltv_h.insert("", "end", values=(fname, row.get("Ревизия", ""),
                                                       row.get("Дата", ""), row.get("Пользователь", ""),
                                                       row.get("Компьютер", ""), row.get("Версия Creo", ""),
                                                       row.get("Что изменено", "")))
                if not own:
                    ltv_h.item(item, tags=("inh",))
                elif row.get("_dt"):
                    own_iso.append(row["_dt"])
        shown = total - inh if hide_inh else total
        if src_found:
            cdate = ""
            try:
                if own_iso:
                    cdate = min(datetime.datetime.fromisoformat(x) for x in own_iso).strftime("%d.%m.%Y")
            except Exception:
                cdate = ""
            lhist_sum.config(text="⚠ модель скопирована из %s%s; записи РАНЬШЕ копии относятся к "
                                  "ИСХОДНОЙ модели · файлов %d, записей %d (унаследованных %d%s)"
                             % (src, (" (копия ~%s)" % cdate) if cdate else "",
                                len(paths), shown, inh, ", скрыты галкой" if hide_inh else ""))
        else:
            lhist_sum.config(text="история «%s»: файлов %d, записей %d" % (m, len(paths), shown))

    def _overview_text():
        """V84: сводка по ВСЕЙ базе одним текстом: статистика, горячие, старые, сироты, дубли, авторы."""
        from collections import Counter
        now = time.time()
        cut_hot = time.strftime("%Y-%m-%d", time.localtime(now - 30 * 86400))  # ts — строка ISO
        cut_old = now - 730 * 86400                       # «старые» — 2 года
        out, con = [], eng.connect()
        try:
            n_files, n_models = con.execute(
                "SELECT COUNT(*), COUNT(DISTINCT model) FROM snapshots").fetchone()
            n_links = con.execute("SELECT COUNT(*) FROM links").fetchone()[0]
            n_der = con.execute("SELECT COUNT(*) FROM derived").fetchone()[0]
            n_ch = con.execute("SELECT COUNT(*) FROM changes").fetchone()[0]
            last_scan = con.execute("SELECT MAX(ts) FROM changes").fetchone()[0] or "—"
            out.append("БАЗА: файлов %d · моделей %d · связей %d · производных %d · журнал правок %d"
                       % (n_files, n_models, n_links, n_der, n_ch))
            out.append("последний скан: %s · сводка собрана: %s"
                       % (last_scan, time.strftime("%d.%m.%Y %H:%M", time.localtime(now))))
            marks = {}                             # V86: номер строки (1-based) -> модель (клик = переход)
            # множества моделей — ОДНИМ проходом заранее: фильтр шаблонов + раздел «Сироты»
            models = {r[0] for r in con.execute(
                "SELECT DISTINCT model FROM snapshots WHERE model != ''")}
            children = {r[0] for r in con.execute(
                "SELECT DISTINCT child FROM links WHERE child != ''")}
            parents = {r[0] for r in con.execute(
                "SELECT DISTINCT parent FROM links WHERE parent != ''")}
            # ГОРЯЧИЕ: реальные изменения паспортов (modify) за 30 дней
            rows = con.execute("SELECT item, ts FROM changes WHERE kind='modify' AND ts >= ? "
                               "ORDER BY id DESC", (cut_hot,)).fetchall()
            hot, hot_ts = Counter(), {}
            skipped = set()
            for item, ts in rows:
                m = eng.stem(os.path.basename(item or ""))
                if len(m) < 3 or m not in models:   # V86: шаблоны/нет в базе — мусор журнала
                    if m:
                        skipped.add(m)
                    continue
                hot[m] += 1
                hot_ts.setdefault(m, ts)              # ORDER BY id DESC → первая встреча самая свежая
            out.append("")
            out.append("ГОРЯЧИЕ ПРАВКИ за 30 дней: записей %d, моделей %d" % (len(rows), len(hot)))
            if skipped:
                out.append("   (шаблонных/не найдено в базе опущено: %d моделей)" % len(skipped))
            if not hot:
                out.append("   — правок паспортов за период не было")
            for m, c in hot.most_common(15):
                out.append("   %4d  %-42s  последняя %s" % (c, m[:42], hot_ts.get(m, "")[:19]))
                marks[len(out)] = m                  # V86: клик по этой строке = переход на модель
            if len(hot) > 15:
                out.append("   … ещё %d моделей" % (len(hot) - 15))
            # СТАРЫЕ: файл модели не менялся больше 2 лет
            n_old = con.execute("SELECT COUNT(*) FROM (SELECT model FROM snapshots "
                                "WHERE model != '' GROUP BY model HAVING MAX(mtime) < ?)",
                                (cut_old,)).fetchone()[0]
            old = con.execute("SELECT model, MAX(mtime) FROM snapshots WHERE model != '' "
                              "GROUP BY model HAVING MAX(mtime) < ? ORDER BY 2 LIMIT 15",
                              (cut_old,)).fetchall()
            out.append("")
            out.append("СТАРЫЕ (файл не менялся >2 лет): моделей %d" % n_old)
            for m, mt in old:
                out.append("   %-46s %s" % (m[:46],
                                            time.strftime("%d.%m.%Y", time.localtime(mt or 0))))
                marks[len(out)] = m                  # V86: клик = переход
            if n_old > 15:
                out.append("   … ещё %d" % (n_old - 15))
            # СИРОТЫ: не входит ни в одну сборку (множества вычислены выше)
            orphans = models - children
            solo = sorted(orphans - parents)
            out.append("")
            out.append("СИРОТЫ: не входит ни в одну сборку — %d (верхних сборок %d, "
                       "одиночных файлов %d)" % (len(orphans), len(orphans & parents), len(solo)))
            if solo:
                info = eng.models_info(solo[:20])
                for m in solo[:20]:
                    i8 = info.get(m, ("", "", "", 0, "", "", 0, 0))
                    out.append("   %-40s %s" % (m[:40], (i8[1] or i8[0] or "")[:44]))
                    marks[len(out)] = m              # V86: клик = переход
                if len(solo) > 20:
                    out.append("   … ещё %d" % (len(solo) - 20))
            # ДУБЛИ: модель в нескольких папках
            mp = {}
            for m, f in con.execute("SELECT DISTINCT model, folder FROM snapshots "
                                    "WHERE model != '' AND folder != ''"):
                mp.setdefault(m, set()).add(f)
            dups = sorted(((len(fs), m) for m, fs in mp.items() if len(fs) > 1), reverse=True)
            out.append("")
            out.append("ДУБЛИ (модель в нескольких папках): моделей %d" % len(dups))
            for c, m in dups[:10]:
                out.append("   %-44s папок: %d" % (m[:44], c))
                marks[len(out)] = m                  # V86: клик = переход
            if len(dups) > 10:
                out.append("   … ещё %d" % (len(dups) - 10))
            # ОДИНАКОВЫЙ ОБЪЁМ: возможные копии
            n_vol = con.execute("SELECT COUNT(*) FROM (SELECT volume FROM snapshots "
                                "WHERE volume > 0 GROUP BY volume "
                                "HAVING COUNT(DISTINCT model) > 1)").fetchone()[0]
            vols = con.execute("SELECT volume, COUNT(DISTINCT model) FROM snapshots "
                               "WHERE volume > 0 GROUP BY volume "
                               "HAVING COUNT(DISTINCT model) > 1 ORDER BY 2 DESC LIMIT 8").fetchall()
            out.append("")
            out.append("ОДИНАКОВЫЙ ОБЪЁМ (возможные копии): сочетаний %d, топ-8" % n_vol)
            if not vols:
                out.append("   — совпадений объёмов нет")
            for v, c in vols:
                ms = [r[0] for r in con.execute(
                    "SELECT DISTINCT model FROM snapshots WHERE volume = ? LIMIT 3", (v,))]
                out.append("   %10.0f мм³: моделей %d — %s" % (v, c, ", ".join(ms)))
            # АВТОРЫ в журнале правок
            authors = con.execute("SELECT who, COUNT(*) FROM changes WHERE who != '' "
                                  "GROUP BY who ORDER BY 2 DESC LIMIT 8").fetchall()
            n_anon = con.execute("SELECT COUNT(*) FROM changes WHERE who = ''").fetchone()[0]
            out.append("")
            out.append("АВТОРЫ В ЖУРНАЛЕ ПРАВОК (записей %d, без автора %d):" % (n_ch, n_anon))
            if not authors:
                out.append("   — авторы не записаны")
            for who, c in authors:
                out.append("   %-18s %d" % (who[:18], c))
        finally:
            con.close()
        return "\n".join(out), marks                 # V86: (текст, карта строк -> модель для кликов)

    def _ov_dbl(ev=None):
        """V86/V88: двойной клик по строке «Обзора» = нижнее окно переходит на модель этой строки.
        V88: обзор теперь в ВЕРХНЕМ окне — клик по нему приравнен к выбору сверху (pick=True)."""
        try:
            line = int(otv.index("@%d,%d" % (ev.x, ev.y)).split(".")[0])
            m = (_last.get("ov_marks") or {}).get(line)
            if m:
                _bottom_show(m, pick=True)
        except Exception:
            pass

    def _overview_show(force=False):
        """V84: вкладка «Обзор» — сводка по всей базе (кэш в _last['ov_text']; «Обновить» = force)."""
        try:
            otv.configure(state="normal")
            otv.delete("1.0", "end")
            otv.bind("<Double-1>", _ov_dbl)             # V86: replace тем же хэндлером безвреден
            if force or not _last.get("ov_text"):
                _last["ov_text"], _last["ov_marks"] = _overview_text()
                _last["ov_built"] = time.strftime("%d.%m.%Y %H:%M:%S")
            otv.insert("end", _last["ov_text"] + "\n")
        except Exception as e:                          # вкладка не должна ронять окно
            try:
                otv.configure(state="normal")
                otv.insert("end", "сводка не построена: %s" % e)
            except Exception:
                pass
        finally:
            try:
                otv.configure(state="disabled")
            except Exception:
                pass
        try:
            ovs_sum.config(text="обзор базы от %s · «Обновить» — пересчитать"
                           % _last.get("ov_built", "?"))
        except Exception:
            pass

    def _heat_color(ts):
        """V91: цвет свежести ячейки карты по mtime (0/нет даты — серый)."""
        if not ts:
            return "#b8bfc7"
        age = time.time() - ts
        if age <= 30 * 86400:
            return "#e8963d"                   # правки за 30 дней — горячий
        if age <= 180 * 86400:
            return "#e8c93d"
        if age <= 365 * 86400:
            return "#a8cbe8"
        if age <= 730 * 86400:
            return "#7fa3c4"
        return "#b8bfc7"                        # старше 2 лет / нет данных

    def _squarify(values, x, y, w, h):
        """V91: squarified treemap (Bruls) — значения -> прямоугольники того же порядка."""
        n = len(values)
        rects = [None] * n
        total = float(sum(values)) or 1.0
        scale = (w * h) / total
        vals = [max(v, 0.01) * scale for v in values]

        def worst(row, side):
            s = sum(row)
            if s <= 0 or side <= 0:
                return float("inf")
            return max(side * side * max(row) / (s * s), (s * s) / (side * side * min(row)))

        def place(row, rids, x, y, w, h):
            s = sum(row)
            if w >= h:                          # ряд поперёк — сверху, ячейки слева направо
                th = s / w if w else 0
                cx = x
                for v, i in zip(row, rids):
                    rw = v / th if th else 0
                    rects[i] = (cx, y, rw, th)
                    cx += rw
                return x, y + th, w, h - th
            tw = s / h if h else 0              # ряд вдоль — слева, ячейки сверху вниз
            cy = y
            for v, i in zip(row, rids):
                rh = v / tw if tw else 0
                rects[i] = (x, cy, tw, rh)
                cy += rh
            return x + tw, y, w - tw, h

        row, rids = [], []
        i = 0
        while i < n:
            side = w if w >= h else h
            if not row or worst(row + [vals[i]], side) <= worst(row, side):
                row.append(vals[i])
                rids.append(i)
                i += 1
            else:
                x, y, w, h = place(row, rids, x, y, w, h)
                row, rids = [], []
        if row:
            place(row, rids, x, y, w, h)
        return rects

    def _map_help():
        """V213: справка «Карта» — владелец: «непонятно, из чего блок и что показывает цвет»."""
        try:
            messagebox.showinfo("Карта — что это", (
                "КАРТА — карта склада (treemap).\n\n"
                "• РАЗМЕР блока = сколько моделей в папке (крупнее папка — больше моделей).\n"
                "• ЦВЕТ блока = свежесть последней правки модели в папке; расшифровка — в легенде\n"
                "  над картой (оранжевый = правки за 30 дней, серый = старше 2 лет / нет данных).\n"
                "• КЛИК по папке = открыть её модели; клик по модели = выбрать её в нижнем окне.\n"
                "• «← Все папки» = назад к списку папок.\n"
                "• НАВЕДИ КУРСОР на блок — покажу папку/модель и дату последней правки.\n"
                "• Колесо = прокрутка/масштаб, тянуть = двигать, Shift+колесо = вбок.\n\n"
                "Показаны первые 40 папок; остальные — одним блоком «…прочее»."))
        except Exception:
            pass

    def _river_help():
        """V213: справка «Река» — расшифровка лент, бинов и метрики шапки."""
        try:
            messagebox.showinfo("Река — что это", (
                "РЕКА — журнал правок во времени (таблица changes).\n\n"
                "• КАЖДАЯ ЛЕНТА (поток) = одна модель; её высота в бине = сколько правок\n"
                "  в этом периоде (день/неделя/месяц).\n"
                "• «шаг» — размер бина (авто = день при коротком журнале, иначе неделя/месяц).\n"
                "• «периодов» — показать только последние N бинов (0 = вся история).\n"
                "• «топ» — сколько моделей-лент рисовать (самые активные).\n"
                "• «+ новые (скан)» — учитывать события kind='new' (первая запись паспорта),\n"
                "  а не только kind='modify' (реальные изменения).\n"
                "• «топ-T = M правок (X.X% всех)» — сколько правок даёт ТОП из самых активных\n"
                "  моделей. ВНИМАНИЕ: правки «размазаны» по десяткам тысяч моделей, поэтому доля\n"
                "  МАЛА (замер 17.11.2026: топ-10 = 215 из 72241 = 0.3%) — это норма, а не ошибка.\n"
                "• Клик по ленте = выбрать модель в нижнем окне; колесо = прокрутка/зум.\n\n"
                "Стартовые «шаг/периодов/топ/новые» задаются в ⚙ НАСТРОЙКИ → группа ПОКАЗ\n"
                "(ключи river_step/river_periods/river_top/river_new)."))
        except Exception:
            pass

    def _map_data():
        """V91: данные карты — [(папка, [(модель, mtime)])], папки по убыванию числа моделей."""
        con = eng.connect()
        try:
            rows = con.execute("SELECT model, folder, MAX(mtime) FROM snapshots "
                               "WHERE model != '' GROUP BY model").fetchall()
        finally:
            con.close()
        by_folder = {}
        for m, f, mt in rows:
            by_folder.setdefault(f or "(без папки)", []).append((m, mt or 0))
        return sorted(by_folder.items(), key=lambda kv: -len(kv[1]))

    def _map_press(ev):
        """V94: нажатие на карту — запомнить точку (клик и тянка разводятся порогом 4 px)."""
        _last["mp_p"] = [ev.x, ev.y, False]
        try:
            map_canvas.scan_mark(ev.x, ev.y)
        except Exception:
            pass

    def _map_drag(ev):
        """V94: тянуть = двигать картинку (пока не прошли порог — это ещё клик)."""
        st = _last.get("mp_p")
        try:
            if st and not st[2] and (abs(ev.x - st[0]) + abs(ev.y - st[1])) > 4:
                st[2] = True
            if st and st[2]:
                map_canvas.scan_dragto(ev.x, ev.y, gain=1)
        except Exception:
            pass

    def _map_release(ev):
        st = _last.get("mp_p")
        _last["mp_p"] = None
        if st and not st[2]:
            _map_click(ev)                          # без движения = клик (открыть/выбрать)

    def _map_click(ev):
        """V94: уровень папок — клик по папке = открыть; уровень моделей = выбор внизу.
        Координаты — через canvasx/canvasy (канвас может быть сдвинут зумом/паном)."""
        try:
            x, y = map_canvas.canvasx(ev.x), map_canvas.canvasy(ev.y)
            for it in reversed(map_canvas.find_overlapping(x - 2, y - 2, x + 2, y + 2)):
                for t in map_canvas.gettags(it):
                    if t.startswith("f:"):
                        _map_open(t[2:])
                        return
                    if t.startswith("m:"):
                        _bottom_show(t[2:], pick=True)
                        return
        except Exception:
            pass

    def _map_open(folder):
        """V93: навигация карты: '' = все папки, иначе — мозаика моделей одной папки."""
        _last["mp_folder"] = folder or ""
        try:
            btn_map_back.state(["!disabled"] if _last["mp_folder"] else ["disabled"])
        except Exception:
            pass
        _map_show()

    def _map_motion(ev):
        """V94: курсор-«рука»; V212 (S4): подсказка — папка/модель + дата последней правки."""
        try:
            x, y = map_canvas.canvasx(ev.x), map_canvas.canvasy(ev.y)
            ids = map_canvas.find_overlapping(x - 2, y - 2, x + 2, y + 2)
            hot = ""
            tip = _MAP_TIP_HINT
            if ids:
                for t in map_canvas.gettags(ids[-1]):
                    if t.startswith("f:"):
                        hot = "hand2"
                        fn = t[2:]
                        ms = (_last.get("mp_by_folder") or {}).get(fn) or []
                        fresh = max((mt for _m, mt in ms), default=0)
                        tip = "папка: %s — моделей %d · свежесть %s" % (
                            fn, len(ms),
                            time.strftime("%d.%m.%Y", time.localtime(fresh))
                            if fresh else "нет данных")
                    elif t.startswith("m:"):
                        hot = "hand2"
                        mm = t[2:]
                        mt = (_last.get("mp_meta") or {}).get(mm, 0)
                        tip = "модель: %s — последняя правка %s" % (
                            mm, time.strftime("%d.%m.%Y", time.localtime(mt))
                            if mt else "нет данных")
            if hot != _last.get("mp_cur"):
                _last["mp_cur"] = hot
                map_canvas.config(cursor=hot)
            if tip != _last.get("mp_tip"):
                _last["mp_tip"] = tip
                maps_tip.config(text=tip)
        except Exception:
            pass

    def _map_wheel(ev):
        _cv_wheel_smart(map_canvas, ev)             # V94: прокрутка или зум — см. helper

    def _map_zoom(f):
        _cv_zoom_btn(map_canvas, f)                 # V94: кнопки −/+

    # ==== V95: «Река» — handlers + агрегация журнала по месяцам ====
    def _river_press(ev):
        _cv_press(river_canvas, "rv_p", ev)

    def _river_drag(ev):
        _cv_drag(river_canvas, "rv_p", ev)

    def _river_release(ev):
        """Клик (без тянки) по потоку = нижнее окно переходит на модель."""
        st = _last.get("rv_p")
        _last["rv_p"] = None
        if st and st[2]:
            return
        try:
            x, y = river_canvas.canvasx(ev.x), river_canvas.canvasy(ev.y)
            for it in reversed(river_canvas.find_overlapping(x - 1, y - 1, x + 1, y + 1)):
                for t in river_canvas.gettags(it):
                    if t.startswith("m:"):
                        _bottom_show(t[2:], pick=True)
                        return
        except Exception:
            pass

    def _river_motion(ev):
        try:
            x, y = river_canvas.canvasx(ev.x), river_canvas.canvasy(ev.y)
            ids = river_canvas.find_overlapping(x - 1, y - 1, x + 1, y + 1)
            hot = ""
            if ids and any(t.startswith("m:") for t in river_canvas.gettags(ids[-1])):
                hot = "hand2"
            if hot != _last.get("rv_cur"):
                _last["rv_cur"] = hot
                river_canvas.config(cursor=hot)
        except Exception:
            pass

    def _river_wheel(ev):
        _cv_wheel_smart(river_canvas, ev)

    def _river_zoom(f):
        _cv_zoom_btn(river_canvas, f)

    def _river_resize(ev=None):
        if _last.get("rv_rz"):
            try:
                root.after_cancel(_last["rv_rz"])
            except Exception:
                pass
        if not _last.get("rv_sig"):
            return
        _last["rv_rz"] = root.after(250, lambda: _river_show())

    def _river_data(step, back, top_n, with_new):
        """V96: журнал → [(модель, [n по бинам])], бины (даты), фактический шаг, записи, модели.
        Шаг: ≤62 дня — день, ≤240 — неделя, иначе месяц (auto). kind='new' — волна скана."""
        from collections import Counter
        con = eng.connect()
        try:
            min_ts = con.execute("SELECT MIN(ts) FROM changes").fetchone()[0]
            models = {r[0] for r in con.execute(
                "SELECT DISTINCT model FROM snapshots WHERE model != ''")}
            kinds = ("modify", "new") if with_new else ("modify",)
            q = ",".join("?" * len(kinds))
            rows = con.execute("SELECT ts, item FROM changes WHERE kind IN (%s)" % q,
                               list(kinds)).fetchall()
        finally:
            con.close()
        if not rows:
            return [], [], "m", 0, 0

        def pdate(s):
            # V213: логика форматов вынесена в `parse_change_date` (тестируется отдельно).
            return parse_change_date(s)

        dates = [pdate(r[0]) for r in rows]
        dmin = min((d for d in dates if d), default=None)
        if not dmin:
            return [], [], "m", 0, 0
        today = datetime.date.today()
        span = (today - dmin).days + 1
        if step == "auto":
            step = "d" if span <= 62 else ("w" if span <= 240 else "m")

        def bstart(d):
            if step == "d":
                return d
            if step == "w":
                return d - datetime.timedelta(days=d.weekday())
            return d.replace(day=1)

        bins, cur = [], bstart(today)
        if back and back > 0:                    # последние N бинов
            stops = []
            for _ in range(back):
                stops.append(cur)
                if step == "m":
                    y, mo = (cur.year - 1, 12) if cur.month == 1 else (cur.year, cur.month - 1)
                    cur = cur.replace(year=y, month=mo)
                else:
                    cur -= datetime.timedelta(days=1 if step == "d" else 7)
            bins = list(reversed(stops))
        else:                                    # весь журнал
            cur, guard = bstart(dmin), 0
            while cur <= bstart(today) and guard < 1500:
                bins.append(cur)
                if step == "m":
                    y, mo = (cur.year + 1, 1) if cur.month == 12 else (cur.year, cur.month + 1)
                    cur = cur.replace(year=y, month=mo)
                else:
                    cur += datetime.timedelta(days=1 if step == "d" else 7)
                guard += 1
        if not bins:
            return [], [], step, 0, 0
        idx = {d: i for i, d in enumerate(bins)}
        per = Counter()
        for (ts, item), d in zip(rows, dates):
            if not d:
                continue
            i = idx.get(bstart(d))
            if i is None:
                continue
            m = eng.stem(os.path.basename(item or ""))
            if m in models:
                per[(m, i)] += 1
        tot = Counter()
        for (m, _i), c in per.items():
            tot[m] += c
        top = [m for m, _ in tot.most_common(top_n)]
        flows = {m: [0] * len(bins) for m in top}
        for (m, i), c in per.items():
            if m in flows:
                flows[m][i] += c
        return [(m, flows[m]) for m in top], bins, step, sum(tot.values()), len(tot)

    def _river_show(force=False):
        """V96: «Река» — stacked-потоки по бинам журнала (день/неделя/месяц; кэш по настройкам)."""
        t0 = time.time()
        step_lbl = {"авто": "auto", "день": "d", "неделя": "w", "месяц": "m"}
        try:
            step = step_lbl.get(rv_step.get(), "auto")
        except Exception:
            step = "auto"
        try:
            back = max(0, int(str(rv_back.get() or 0)))
        except Exception:
            back = 0
        try:
            top_n = int(str(rv_top.get() or 10))
        except Exception:
            top_n = 10
        try:
            with_new = bool(rv_new.instate(["selected"]))
        except Exception:
            with_new = False
        sig = (step, back, top_n, with_new)
        try:
            if force or _last.get("rv_sig") != sig or not _last.get("rv_streams"):
                rv_sum.config(text="считаю журнал правок…")
                _last["rv_streams"], _last["rv_bins"], _last["rv_step_res"], \
                    _last["rv_rows"], _last["rv_models"] = \
                    _river_data(step, back, top_n, with_new)
                _last["rv_sig"] = sig
            cv = river_canvas
            cv.delete("all")
            cv.config(cursor="")
            _last["rv_cur"] = ""
            streams = _last.get("rv_streams") or []
            bins = _last.get("rv_bins") or []
            step_res = _last.get("rv_step_res") or "m"
            if not streams or not bins:
                rv_sum.config(text="нет правок журнала (kind=modify%s) — возможно, базу только что "
                                   "пересканировали" % (", new" if with_new else ""))
                return
            w = max(cv.winfo_width(), 600)
            h = max(cv.winfo_height(), 300)
            n = len(bins)
            # V118: РЕКА «ЗАСТЫЛА» — двигать было нечего! Владелец: «река вроде как застыла,
            # динамики не видно». Причина: ширина холста = `max(ширина окна, n*26)`, и при малом
            # числе бинов (напр. 4-5 месяцев) всё УМЕЩАЛОСЬ в окно → ни прокрутки, ни зума
            # (колесо зумит только когда контент переполнен, и зум сбрасывался при resize).
            # Теперь: у каждого бина ГАРАНТИРОВАННАЯ ширина (крупнее для дня/недели), поэтому река
            # шире окна и её реально видно в движении; зум и сдвиг сохраняются (см. _river_keepscale).
            per_bin = 46 if step_res == "m" else (64 if step_res == "w" else 34)
            W = max(w, n * per_bin + 72)
            pad_l, pad_t, axis_h = 56, 12, 24
            plot_h = h - pad_t - axis_h
            xs = [pad_l + i * (W - pad_l - 16) / float(max(n - 1, 1)) for i in range(n)]
            totals = [sum(s[1][i] for s in streams) for i in range(n)]
            peak = max(totals) or 1
            scale = plot_h / float(peak)
            pal = ("#5b8db8", "#6fbf7c", "#e8a33d", "#b07cd1", "#c47a3a",
                   "#4ab0b0", "#d16a8a", "#7f9c4a", "#8a7bd1", "#c9a227")
            cum = [0] * n
            ci = 0
            for name, vals in streams:
                if max(vals) <= 0:
                    continue
                bottom = list(cum)
                topv = [bottom[i] + vals[i] for i in range(n)]
                col = pal[ci % len(pal)]
                ci += 1
                pts = [(xs[i], pad_t + plot_h - bottom[i] * scale) for i in range(n)]
                pts += [(xs[i], pad_t + plot_h - topv[i] * scale) for i in range(n - 1, -1, -1)]
                cv.create_polygon(pts, fill=col, outline="#ffffff", width=1,
                                  tags=("band", "m:" + name))
                mi = max(range(n), key=lambda i: vals[i])
                if vals[mi] * scale >= 12:         # подпись у пикового месяца потока
                    lbl = name if len(name) <= 20 else name[:18] + "…"
                    cv.create_text(xs[mi], pad_t + plot_h - (bottom[mi] + topv[mi]) / 2 * scale,
                                   text=lbl, font=("Segoe UI", 8, "bold"), fill="#20303c")
                cum = topv
            # ось времени: подписи с шагом, границы месяцев/лет — линиями
            stride = 1 if n <= 18 else (n + 17) // 18
            for i, d in enumerate(bins):
                if step_res in ("d", "w"):
                    lab = "%02d.%02d" % (d.day, d.month)
                    strong = d.day == 1
                else:
                    lab = "%02d.%02d" % (d.month, d.year % 100)
                    strong = d.month == 1
                if strong:
                    cv.create_line(xs[i], pad_t - 5, xs[i], pad_t + plot_h, fill="#c2c8d0")
                    if step_res in ("d", "w"):
                        cv.create_text(xs[i], pad_t - 7, anchor="s",
                                       text="%02d.%02d" % (d.month, d.year % 100),
                                       font=("Segoe UI", 8, "bold"), fill="#333")
                if i % stride == 0:
                    cv.create_line(xs[i], pad_t, xs[i], pad_t + plot_h, fill="#eceef1")
                    cv.create_text(xs[i], h - axis_h + 10, text=lab,
                                   font=("Segoe UI", 8), fill="#555")
            for frac in (0.0, 0.5, 1.0):           # сетка значений
                yv = pad_t + plot_h - frac * plot_h
                cv.create_line(pad_l - 6, yv, W - 16, yv, fill="#e6e8ec")
                cv.create_text(4, yv, anchor="w", text="%d" % int(frac * peak),
                               font=("Segoe UI", 8), fill="#777")
            cv.create_line(pad_l - 6, pad_t + plot_h, W - 16, pad_t + plot_h, fill="#999")
            cv.config(scrollregion=cv.bbox("all"))
            top_sum = sum(sum(s[1]) for s in streams)
            peak_i = totals.index(max(totals))
            step_ru = {"d": "день", "w": "неделя", "m": "месяц"}.get(step_res, step_res)
            # 🔴 V212: «% правок» показывал 0 ПО СУЩЕСТВУ (правки размазаны по десяткам тысяч
            # моделей: замер 17.11.2026 — топ-10 = 215 из 72241 = 0.3%). Показываем ДОЛЮ ДРОБНО
            # (одна цифра) + АБСОЛЮТ, иначе «0%» врало. Доля считается `river_share_pct`.
            rows_n, nmod = _last.get("rv_rows", 0), _last.get("rv_models", 0)
            share = river_share_pct(top_sum, rows_n)
            rv_sum.config(text="река (шаг %s): правок %d · моделей с правками %d · "
                               "топ-%d = %d правок (%.1f%% всех) · пик %s (%d) · "
                               "клик по потоку = модель · %.1f с"
                          % (step_ru, rows_n, nmod, top_n, top_sum, share,
                             bins[peak_i].strftime("%d.%m.%Y"), max(totals), time.time() - t0))
        except Exception as e:                      # вкладка не должна ронять окно
            try:
                rv_sum.config(text="река не построена: %s" % e)
            except Exception:
                pass

    _mp_rz = {"id": None}

    def _map_resize(ev=None):
        """V91: перерисовать карту после изменения размера (debounce 250 мс; без первый-запусков)."""
        if _mp_rz["id"]:
            try:
                root.after_cancel(_mp_rz["id"])
            except Exception:
                pass
            _mp_rz["id"] = None
        if not _last.get("mp_data"):
            return                               # карту ещё не строили — базу на пустом месте не тянем
        _mp_rz["id"] = root.after(250, lambda: _map_show())

    def _map_show(force=False):
        """V93: «Карта» — drill-down treemap: папки → модели (кэш в _last['mp_data'])."""
        t0 = time.time()
        try:
            if force or not _last.get("mp_data"):
                _last["mp_data"] = _map_data()
                _last["mp_built"] = time.strftime("%d.%m.%Y %H:%M:%S")
                # 🔴 V212 (S4): индексы для подсказки при наведении (поиск O(1), не по строкам).
                _last["mp_by_folder"] = {f: ms for f, ms in _last["mp_data"]}
                _last["mp_meta"] = {m: mt for _f, ms in _last["mp_data"] for m, mt in ms}
            data = _last["mp_data"]
            folder = _last.get("mp_folder") or ""
            map_canvas.delete("all")
            map_canvas.config(cursor="")
            _last["mp_cur"] = ""
            _last["mp_tip"] = _MAP_TIP_HINT
            try:                                    # 🔴 V212 (S4): сброс строки подсказки
                maps_tip.config(text=_MAP_TIP_HINT)
            except Exception:
                pass
            w = max(map_canvas.winfo_width(), 600)
            h = max(map_canvas.winfo_height(), 380)
            if not folder:
                # УРОВЕНЬ ПАПОК: крупные блоки — размер = число моделей, цвет = свежесть
                folders = [(f, v) for f, v in data[:40]]
                fvals = [max(len(v), 1) for _, v in folders]
                rest_n = sum(len(v) for _, v in data[40:])
                if rest_n:
                    folders.append(("…прочее: %d папок" % (len(data) - 40), []))
                    fvals.append(rest_n)
                frects = _squarify(fvals, 0, 0, w, h)
                for (fname, models), cnt, (fx, fy, fw, fh) in zip(folders, fvals, frects):
                    fx, fy = fx + 1, fy + 1
                    fw, fh = max(fw - 2, 2), max(fh - 2, 2)
                    fresh = max((mt for _m, mt in models), default=0)
                    drill = bool(models) and not fname.startswith("…")
                    tg = ("cell", "f:" + fname) if drill else ("cell",)
                    map_canvas.create_rectangle(fx, fy, fx + fw, fy + fh,
                                                fill=_heat_color(fresh), outline="#ffffff",
                                                tags=tg)
                    # 🔴 V212 (S4): подпись в ДВЕ строки — ИМЯ папки (жирно) + хвост пути (мелко).
                    # Было: одна строка «…последние 38 знаков» — имя папки терялось в хвосте пути.
                    _parts = [p for p in fname.replace("\\", "/").split("/") if p]
                    leaf = _parts[-1] if _parts else fname
                    tail = "/".join(_parts[-3:-1])
                    if len(leaf) > 34:
                        leaf = leaf[:32] + "…"
                    if len(tail) > 34:
                        tail = "…" + tail[-32:]
                    map_canvas.create_text(fx + 8, fy + 6, anchor="nw", text=leaf,
                                           font=("Segoe UI", 10, "bold"), fill="#1c2733",
                                           width=max(fw - 16, 30), tags=tg)
                    if tail and fh >= 44:
                        map_canvas.create_text(fx + 8, fy + 24, anchor="nw", text=tail,
                                               font=("Segoe UI", 8), fill="#4a5764",
                                               width=max(fw - 16, 30), tags=tg)
                    if fh >= 36:
                        map_canvas.create_text(fx + 8, fy + fh - 8, anchor="sw",
                                               text="%d моделей" % cnt,
                                               font=("Segoe UI", 9), fill="#33404c", tags=tg)
                maps_sum.config(text="карта базы от %s: папок %d · моделей %d · "
                                  "КЛИК ПО ПАПКЕ = открыть её модели · цвет блока = свежесть "
                                  "последней правки · %.2f с"
                                % (_last.get("mp_built", "?"), len(data), sum(fvals),
                                   time.time() - t0))
            else:
                # УРОВЕНЬ МОДЕЛЕЙ ОДНОЙ ПАПКИ: ячейки читаемого размера, клик = выбор внизу
                models = dict(data).get(folder, [])
                cells = sorted(models, key=lambda r: -r[1])[:500]
                rest = len(models) - len(cells)
                title = folder if len(folder) <= 90 else "…" + folder[-88:]
                map_canvas.create_text(10, 8, anchor="nw", text="Папка: " + title,
                                       font=("Segoe UI", 11, "bold"), fill="#1c2733")
                if cells:
                    crects = _squarify([1] * len(cells), 0, 32, w, max(h - 34, 60))
                    for (m, mt), (cx, cy, cw, ch) in zip(cells, crects):
                        if cw < 1 or ch < 1:
                            continue
                        map_canvas.create_rectangle(cx, cy, cx + cw, cy + ch,
                                                    fill=_heat_color(mt), outline="#fbfbfb",
                                                    tags=("cell", "m:" + m))
                        if cw >= 60 and ch >= 15:
                            nm = m if len(m) <= 22 else m[:20] + "…"
                            map_canvas.create_text(cx + 4, cy + 3, anchor="nw", text=nm,
                                                   font=("Segoe UI", 8), fill="#1c2733",
                                                   tags=("cell", "m:" + m))
                maps_sum.config(text="папка «%s»: моделей %d%s · КЛИК ПО МОДЕЛИ = выбор внизу · "
                                  "«← Все папки» — назад · %.2f с"
                                % (folder, len(models),
                                   (" (показано первых %d)" % len(cells)) if rest > 0 else "",
                                   time.time() - t0))
        except Exception as e:                  # вкладка не должна ронять окно
            try:
                map_canvas.delete("all")
                map_canvas.create_text(10, 10, anchor="nw", text="карта не построена: %s" % e,
                                       fill="#a00", font=("Segoe UI", 10))
            except Exception:
                pass

    def _graph_data(model, ddown=4, dup=3):
        """V85: узлы/рёбра «Графа»: корень (level 0), состав вниз, входимость вверх, из чего сделана.

        🔴 V144 (владелец: «графа построение тут тоже нет», «связи должны быть разборчивыми»):
        ВИД КАЖДОЙ СВЯЗИ берём из ГОТОВЫХ таблиц GRAPH (`graph_edges.kind`), которые строит
        `plm_graph_build.py`: structure · inherit · derive · copy · variant. Раньше окно знало
        только «down/up/der» — вид наследования/копии/производной терялся, и линии были однотипны.
        """
        root = eng.stem(model or "")
        nodes, edges = {}, []
        if not root:
            return nodes, edges
        # КАРТА ВИДОВ из готового графа: (a,b) → kind (structure/inherit/derive/copy/variant)
        kinds = {}
        try:
            from creo_read import canon_model as _cm
            import plm_links as _L
            for e in _L.edges(eng):
                kinds[(_cm(e["from"]), _cm(e["to"]))] = e["kind"]
        except Exception:
            kinds = {}

        def _vid(a, b, default):
            return kinds.get((_cm(a), _cm(b)), default)

        nodes[root] = {"kind": "root", "level": 0, "vid": ""}
        down = eng.plm_down_data(root, ddown)
        up = eng.plm_up_data(root, dup)
        # 🔴 V211: ПРЕДЕЛЫ ГРАФА — ИЗ НАСТРОЕК (раньше были зашиты 1500/безлимит ⇒ «граф не реагирует
        # на настройки»). Уровни (ddown/dup) приходят из спинбоксов панели, пределы — из реестра.
        try:
            cap = max(20, int(settings.get("graph_nodes_max", 120) or 120))
        except Exception:
            cap = 120
        try:
            child_max = max(1, int(settings.get("graph_children_max", 25) or 25))
        except Exception:
            child_max = 25
        level, frontier = 0, [root]                   # вниз: BFS по уровням
        while frontier and level < ddown and len(nodes) < cap:
            nxt = []
            for m in frontier:
                for ch, q in (down.get(m, []) or [])[:child_max]:
                    if ch in nodes:
                        edges.append((m, ch, "down", q))     # оба конца есть
                    elif len(nodes) < cap:                   # cap: ни узла, ни ребра
                        nodes[ch] = {"kind": "down", "level": level + 1}
                        edges.append((m, ch, "down", q))
                        nxt.append(ch)
            frontier, level = nxt, level + 1
        level, frontier = 0, [root]                   # вверх: level отрицательный
        while frontier and level > -dup and len(nodes) < cap:
            nxt = []
            for m in frontier:
                for p, q in (up.get(m, []) or [])[:child_max]:
                    if p in nodes:                              # узел есть — уровень не двигаем
                        edges.append((m, p, "up", q))
                    elif len(nodes) < cap:                      # cap: ни узла, ни ребра
                        nodes[p] = {"kind": "up", "level": level - 1}
                        edges.append((m, p, "up", q))
                        nxt.append(p)
            frontier, level = nxt, level - 1
        try:
            der = eng.derived_bases(root)[:min(6, child_max)]   # из чего сделана — слева от корня
        except Exception:
            der = []
        if len(nodes) < cap:                          # cap: взрывоопасные шаблоны не рисуем целиком
            for b, k in der:
                if b and b not in nodes:
                    nodes[b] = {"kind": "der", "level": 0}
                    edges.append((b, root, "der", ""))
        # V104: СКЛЕЙКА рёбер — одна линия на пару (a,b,вид), количество суммируется.
        # Грабля владельца: в базе одна пара встречается многократно (по числу путей имени),
        # и в графе одна связь рисовалась десятками линий. Теперь линия одна, число — на ней.
        agg = {}
        for a, b, k, q in edges:
            key = (a, b, k)
            agg[key] = agg.get(key, 0) + (int(q) if str(q).isdigit() else 1)
        edges = [(a, b, k, q) for (a, b, k), q in agg.items()]
        return nodes, edges

    def _graph_layout(nodes, edges):
        """V85: позиции узлов (x в «узлах», y = уровень): пост-обход двух деревьев + сдвиг к общему корню."""
        root = next((n for n, d in nodes.items() if d.get("kind") == "root"), None) or next(iter(nodes))
        down_kids = {n: [] for n in nodes}
        up_kids = {n: [] for n in nodes}
        par_d, par_u = set(), set()                   # у узла ОДИН раскладочный родитель (первый победил)
        for a, b, kind, q in edges:
            if a not in nodes or b not in nodes or a == b:
                continue
            if kind == "down" and b not in par_d:
                down_kids[a].append(b)
                par_d.add(b)
            elif kind == "up" and b not in par_u:
                up_kids[a].append(b)
                par_u.add(b)
        x_d, x_u = {}, {}
        cnt_d, cnt_u = [0.0], [0.0]

        def place(node, kids, out, cnt, guard):
            if node in out:
                return out[node]
            if node in guard:                         # цикл — не углубляемся
                out[node] = cnt[0] + 0.5
                cnt[0] += 1.0
                return out[node]
            ch = [k for k in kids.get(node, []) if k in nodes and k != node]
            if not ch:
                val = cnt[0] + 0.5
                cnt[0] += 1.0
            else:
                xs = [place(k, kids, out, cnt, guard | {node}) for k in ch]
                val = (min(xs) + max(xs)) / 2.0
            out[node] = val
            return val

        place(root, down_kids, x_d, cnt_d, frozenset())
        place(root, up_kids, x_u, cnt_u, frozenset())
        shift = x_d.get(root, 0.0) - x_u.get(root, 0.0)
        for n in x_u:
            x_u[n] += shift                           # подвести вверх-дерево к корню
        x = dict(x_u)
        x.update(x_d)                                 # вниз приоритет при общих узлах
        der = [n for n, d in nodes.items() if d.get("kind") == "der"]
        rx = x.get(root, 0.0)
        for i, n in enumerate(der):
            x[n] = rx - (len(der) - i) - 0.5          # левый ряд уровня 0
        return {n: (x.get(n, 0.0), float(nodes[n]["level"])) for n in nodes}

    def _graph_dbl(ev=None):
        """V85: двойной клик по узлу карты = перестроить низ на эту модель (как везде)."""
        try:
            iid = gr_canvas.find_withtag("current")
            for t in (gr_canvas.gettags(iid[0]) if iid else ()):
                if t.startswith("n:"):
                    _goto_model(t[2:])
                    return
        except Exception:
            pass

    def _graph_drag(ev):
        """V85: тянуть холст за пустое место (по узлу — не тянем, чтобы не мешать кликам)."""
        try:
            if gr_canvas.find_withtag("current"):
                return
            gr_canvas.scan_dragto(ev.x, ev.y, gain=1)
        except Exception:
            pass

    def _graph_wheel(ev):
        """V85: колесо = зум карты к точке курсора."""
        try:
            f = 1.15 if ev.delta > 0 else 1 / 1.15
            cx, cy = gr_canvas.canvasx(ev.x), gr_canvas.canvasy(ev.y)
            gr_canvas.scale("all", cx, cy, f, f)
            gr_canvas.config(scrollregion=gr_canvas.bbox("all"))
        except Exception:
            pass

    def _graph_zoom(f):
        """V85: зум кнопками ± (к центру карты)."""
        try:
            bb = gr_canvas.bbox("all")
            if not bb:
                return
            gr_canvas.scale("all", (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, f, f)
            gr_canvas.config(scrollregion=gr_canvas.bbox("all"))
        except Exception:
            pass

    def _graph_show(force=False):
        """V85: нарисовать карту родословной выбранной модели (вкладка «Граф»)."""
        try:
            gr_canvas.bind("<Double-1>", _graph_dbl)     # replace тем же хэндлером безвреден
            gr_canvas.bind("<Button-1>", lambda e: gr_canvas.scan_mark(e.x, e.y))
            gr_canvas.bind("<B1-Motion>", _graph_drag)
            gr_canvas.bind("<MouseWheel>", _graph_wheel)
            gr_canvas.delete("all")
            root = eng.stem(_last.get("model") or "")
            if not root:
                grs.config(text="выбери изделие в ЛЮБОЙ вкладке сверху — построю карту")
                gr_canvas.create_text(16, 16, anchor="nw", fill="#777", text="нет выбранной модели")
                return
            try:
                ddown = int(gr_dd.get() or 4)
            except Exception:
                ddown = 4
            try:
                dup = int(gr_du.get() or 3)
            except Exception:
                dup = 3
            t0 = time.time()
            nodes, edges = _graph_data(root, ddown, dup)
            if not nodes:
                grs.config(text="нет данных для карты «%s»" % root)
                return
            pos = _graph_layout(nodes, edges)
            # 🔴 V213 (доделка S2): ГЕОМЕТРИЯ И СТРОЙ — ИЗ НАСТРОЕК. В HTML-консоли они уже есть,
            # а окно их игнорировало (владелец: «не нашёл настройку, чтобы граф строился не в
            # горизонталь, а в вертикаль»). Ключи: graph_graph_layout (строй),
            # graph_card_h (высота узла, px), graph_thumb (шаг между узлами уровня, px).
            try:
                _glay = str(settings.get("graph_graph_layout", "row") or "row").strip().lower()
            except Exception:
                _glay = "row"
            _vert = (_glay == "col")                 # уровни СВЕРХУ ВНИЗ (так окно рисовало всегда)
            try:
                nh = min(120, max(24, int(settings.get("graph_card_h", 40) or 40)))
            except Exception:
                nh = 40
            try:
                _gap = max(16, min(200, int(settings.get("graph_thumb", 40) or 40)))
            except Exception:
                _gap = 40
            nw = 158                                 # ширина узла (бейдж типа + подпись Consolas 9)
            _step = max(nh + 12, _gap + 8)
            # 🔴 V216: ЛОКАЛЬНЫЙ РАНГ внутри уровня. Раньше по оси «внутри уровня» шёл ГЛОБАЛЬНЫЙ
            # индекс раскладки (`xi` = счётчик листьев всего дерева): узлы одного уровня
            # разлетались на тысячи пикселей, а уровни стояли вплотную ⇒ карта сжималась в
            # узкую вертикальную линию. Теперь узлы уровня идут компактным столбиком (ранг 0,1,2…).
            _rank = graph_ranks(pos)

            def _xy(xi, lv):
                """(x-индекс раскладки, уровень) -> пиксели. Логика — в `graph_point` (тестируется)."""
                return graph_point(xi, lv, _vert, nw, nh, _step)

            def _xy_node(n):
                """Узел -> пиксели: локальный ранг внутри уровня + уровень (V216)."""
                return _xy(_rank.get(n, 0), pos[n][1])

            def _out(dx):
                """Смещение точки выхода ребра «к соседнему уровню» — см. `graph_out`."""
                return graph_out(dx, _vert, nw, nh)
            fills = {"root": "#ffe9a8", "up": "#d9e8fb", "down": "#eaf7ea", "der": "#fbe3d0"}
            for a, b, kind, q in edges:                 # рёбра (по уровню и СТРОЮ)
                if a not in pos or b not in pos:
                    continue
                x1, y1 = _xy_node(a)
                x2, y2 = _xy_node(b)
                if kind == "der":                        # «из чего сделана» — пунктир к корню
                    if _vert:
                        gr_canvas.create_line(x1 + nw // 2, y1, x2 - nw // 2, y2,
                                              dash=(4, 3), fill="#c47a3a")
                    else:
                        gr_canvas.create_line(x1, y1 + nh // 2, x2, y2 - nh // 2,
                                              dash=(4, 3), fill="#c47a3a")
                else:
                    _lo = nodes[a]["level"] <= nodes[b]["level"]
                    ox, oy = _out(1 if _lo else -1)
                    ex, ey = _out(-1 if _lo else 1)
                    gr_canvas.create_line(x1 + ox, y1 + oy, x2 + ex, y2 + ey, fill="#8aa0b5")
                if q and q != 1:
                    gr_canvas.create_text((x1 + x2) / 2 + 8, (y1 + y2) / 2, text="x%s" % q,
                                          fill="#666", font=("Consolas", 8))
            # V107: ТИП модели у каждого узла графа (владелец: «не понять деталь/сборка/мануфактуринг»).
            # Буква-бейдж Д/С/М/Ч + цвет типа + легенда под картой.
            try:
                _kinds = eng.models_kind([n for n in nodes])      # {модель: ASSEMBLY/PART/...}
            except Exception:
                _kinds = {}

            def _tmark(n):
                k = (_kinds.get(n) or "").upper()
                if k.startswith("ASSEM_MFG") or k == "MFG":
                    return "М", "#c98a5a"
                if k.startswith("ASSEMBLY") or k.startswith("ASM"):
                    return "С", "#4ea8e0"
                if k.startswith("PART") or k.startswith("PRT"):
                    return "Д", "#4ec97a"
                if k.startswith("DRAW"):
                    return "Ч", "#a97cd8"
                return "?", "#9aa7b3"

            for n, (x, y) in pos.items():               # узлы
                d = nodes[n]
                px, py = _xy_node(n)
                gr_canvas.create_rectangle(px - nw // 2, py - nh // 2,
                                           px + nw // 2, py + nh // 2,
                                           fill=fills.get(d["kind"], "#eee"), outline="#555",
                                           tags=("node", "n:" + n))
                mk, mc = _tmark(n)                       # бейдж типа слева от имени
                gr_canvas.create_rectangle(px - nw // 2 + 4, py - 8,
                                           px - nw // 2 + 16, py + 4,
                                           fill=mc, outline="", tags=("node", "n:" + n))
                gr_canvas.create_text(px - nw // 2 + 10, py - 2, text=mk,
                                      font=("Segoe UI", 8, "bold"), fill="#1a1a1a",
                                      tags=("node", "n:" + n))
                label = n if len(n) <= 22 else n[:20] + "…"
                gr_canvas.create_text(px + 8, py, text=label, font=("Consolas", 9),
                                      tags=("node", "n:" + n))
            # V118: ЛЕГЕНДА ТИПОВ — В ШАПКУ ВКЛАДКИ (а не на холст!). Владелец: «подсказки в окне
            # прям на карточках и двигаются вместе с окном». Причина: легенда рисовалась
            # `gr_canvas.create_text` внутри прокручиваемой области → уезжала при сдвиге и
            # накладывалась на узлы. Теперь она в ЛЕЙБЛЕ над картой — всегда на месте.
            _leg = ("тип: Д деталь · С сборка · М мануфактуринг (ЧПУ) · Ч чертёж · строй: %s"
                    % ("вертикально (уровни сверху-вниз)" if _vert
                       else "горизонтально (уровни слева-направо)"))
            gr_canvas.config(scrollregion=gr_canvas.bbox("all"))
            grs.config(text="карта «%s»: узлов %d · рёбер %d · вниз %d / вверх %d · %.2f с"
                            "    |    %s"
                       % (root, len(nodes), len(edges), ddown, dup, time.time() - t0, _leg))
        except Exception as e:                          # вкладка не должна ронять окно
            try:
                grs.config(text="карта не построена: %s" % e)
            except Exception:
                pass

    # ==== V94: общий мышиный кит для «Карты» и «Розы» (прокрутка/зум/тянка) ====
    def _cv_wheel_smart(cv, ev):
        """Колесо: Shift = прокрутка вбок; контент вылез → прокрутка; влез → зум к курсору.
        Всегда есть реакция: на влезающем зумит, на переполненном — мотает."""
        try:
            if ev.state & 0x0001:                      # Shift — горизонтальная прокрутка
                cv.xview_scroll(-1 if ev.delta > 0 else 1, "units")
                return
            bb = cv.bbox("all")
            d = -1 if ev.delta > 0 else 1
            v_over = bool(bb) and bb[3] - bb[1] > cv.winfo_height() + 2
            h_over = bool(bb) and bb[2] - bb[0] > cv.winfo_width() + 2
            if h_over and not v_over:               # контент шире вьюпорта (река) — вбок
                cv.xview_scroll(d, "units")
                return
            if v_over or h_over:
                cv.yview_scroll(d, "units")
                return
            f = 1.15 if ev.delta > 0 else 1 / 1.15
            cv.scale("all", cv.canvasx(ev.x), cv.canvasy(ev.y), f, f)
            cv.config(scrollregion=cv.bbox("all"))
        except Exception:
            pass

    def _cv_zoom_btn(cv, f):
        """Кнопки −/+: зум к центру контента."""
        try:
            bb = cv.bbox("all")
            if not bb:
                return
            cv.scale("all", (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, f, f)
            cv.config(scrollregion=cv.bbox("all"))
        except Exception:
            pass

    def _cv_press(cv, key, ev):
        _last[key] = [ev.x, ev.y, False]
        try:
            cv.scan_mark(ev.x, ev.y)
        except Exception:
            pass

    def _cv_drag(cv, key, ev):
        st = _last.get(key)
        try:
            if st and not st[2] and (abs(ev.x - st[0]) + abs(ev.y - st[1])) > 4:
                st[2] = True
            if st and st[2]:
                cv.scan_dragto(ev.x, ev.y, gain=1)
        except Exception:
            pass

    # ==== V94: «Роза» — sunburst родословной вкладкой нижнего окна ====
    def _roza_press(ev):
        _cv_press(rz_canvas, "rz_p", ev)

    def _roza_drag(ev):
        _cv_drag(rz_canvas, "rz_p", ev)

    def _roza_release(ev):
        """Клик (без тянки) по дуге = нижнее окно переходит на модель — как в «Графе»."""
        st = _last.get("rz_p")
        _last["rz_p"] = None
        if st and st[2]:
            return
        try:
            x, y = rz_canvas.canvasx(ev.x), rz_canvas.canvasy(ev.y)
            for it in reversed(rz_canvas.find_overlapping(x - 1, y - 1, x + 1, y + 1)):
                for t in rz_canvas.gettags(it):
                    if t.startswith("m:"):
                        _goto_model(t[2:])
                        return
        except Exception:
            pass

    def _roza_wheel(ev):
        _cv_wheel_smart(rz_canvas, ev)

    def _roza_zoom(f):
        _cv_zoom_btn(rz_canvas, f)

    def _roza_show(model, force=False):
        """V94: вкладка «Роза» — солнце от модели предмета низа (пусто → подсказка)."""
        model = eng.stem(model or "")
        if not model:
            _last["rz_cur"] = ""
            try:
                rz_canvas.delete("all")
                rz_canvas.config(scrollregion=(0, 0, 0, 0))
                rz_sum.config(text="выбери изделие в ЛЮБОЙ вкладке сверху — построю «Розу»")
            except Exception:
                pass
            return
        if force or model != _last.get("rz_cur") or not rz_canvas.find_all():
            _last["rz_cur"] = model
            _roza_draw()

    def _roza_draw():
        """V94: раскладка колец солнца от _last['rz_cur'] (перенос рендера бывшего отдельного окна)."""
        cv = rz_canvas
        try:
            cv.delete("all")
            root_m = _last.get("rz_cur") or ""
            if not root_m:
                return
            w = max(cv.winfo_width(), 420)
            h = max(cv.winfo_height(), 340)
            cx, cy = w / 2.0, h / 2.0
            r0 = 62
            r2 = min(w, h) * 0.40
            if r2 < r0 + 60:
                r2 = r0 + 60
            r1 = r0 + (r2 - r0) * 0.45
            try:
                ddown = min(3, max(1, int(str(rz_dd.get() or 2))))
            except Exception:
                ddown = 2
            try:
                dup = min(3, max(1, int(str(rz_du.get() or 2))))
            except Exception:
                dup = 2
            down = eng.plm_down_data(root_m, ddown)
            up = eng.plm_up_data(root_m, dup)
            kids = down.get(root_m, []) or []
            pars = up.get(root_m, []) or []
            info = eng.models_info([c for c, _ in kids] + [p for p, _ in pars])
            mfg = {c for c, _ in kids if (info.get(c) or ("",) * 8)[5] == "MFG"}
            try:
                der = [b for b, _k in eng.derived_bases(root_m)[:6] if b]
            except Exception:
                der = []
            DOWN = ("#7cb87c", "#99cba9", "#b8ddc4", "#d4ecdc")
            UP = ("#7cb4dc", "#9cc9e8", "#bcdcee", "#d8ecf6")

            def wt(q):
                return min(q or 1, 10)       # вес сектора: qty с потолком

            def put_sectors(items, a_start, a_end, colors):
                """Сектора 1-го кольца полукруга по весам; возвращает [(модель, a0, ext)]."""
                items = sorted(items, key=lambda r: -wt(r[1]))
                head = items[:18]
                tail = sum(wt(q) for _, q in items[18:])
                total = sum(wt(q) for _, q in head) + tail
                if total <= 0:
                    return []
                span = a_end - a_start
                out, a = [], a_start
                for m, q in head:
                    ext = span * wt(q) / total
                    col = "#e8a33d" if m in mfg else colors[len(out) % len(colors)]
                    cv.create_arc(cx - r1, cy - r1, cx + r1, cy + r1, start=a, extent=ext,
                                  fill=col, outline="#ffffff", style=tk.PIESLICE,
                                  tags=("arc", "m:" + m))
                    out.append((m, a, ext))
                    a += ext
                if tail:
                    cv.create_arc(cx - r1, cy - r1, cx + r1, cy + r1, start=a, extent=a_end - a,
                                  fill="#c9cfd6", outline="#ffffff", style=tk.PIESLICE)
                for m, a0, ext in out:               # подписи 1-го кольца
                    if ext < 12:
                        continue
                    rr = (r0 + r1) / 2.0
                    mid = math.radians(a0 + ext / 2.0)
                    nm = m if len(m) <= 16 else m[:15] + "…"
                    cv.create_text(cx + rr * math.cos(mid), cy + rr * math.sin(mid),
                                   text=nm, font=("Segoe UI", 8, "bold"), fill="#20303c")
                return out

            def ring2(parent_list, data, colors):
                """2-е кольцо: дети каждого родителя внутри его сектора."""
                for i, (m, a0, ext) in enumerate(parent_list):
                    if ext < 8:
                        continue
                    sub = sorted(data.get(m, []) or [], key=lambda r: -wt(r[1]))[:8]
                    tot = sum(wt(q) for _, q in sub)
                    if tot <= 0:
                        continue
                    a = a0
                    for j, (cm, q) in enumerate(sub):
                        cext = ext * wt(q) / tot
                        col = colors[(i + j) % len(colors)]
                        cv.create_arc(cx - r2, cy - r2, cx + r2, cy + r2, start=a, extent=cext,
                                      fill=col, outline="#fbfbfb", style=tk.PIESLICE,
                                      tags=("arc", "m:" + cm))
                        if cext >= 16:
                            rr = (r1 + r2) / 2.0
                            mid = math.radians(a + cext / 2.0)
                            nm = cm if len(cm) <= 18 else cm[:17] + "…"
                            cv.create_text(cx + rr * math.cos(mid), cy + rr * math.sin(mid),
                                           text=nm, font=("Segoe UI", 7), fill="#33404c")
                        a += cext

            # ПОЛУКРУГА: справа вниз (−90..90), слева вверх (90..270)
            d1 = put_sectors(kids, -90, 90, DOWN)
            if der:                                # заготовки/отливки — коричневые пунктиром
                ext_each = min(24.0, 80.0 / max(len(der), 1))
                a = 90 - ext_each * len(der)
                for b in der:
                    cv.create_arc(cx - r1, cy - r1, cx + r1, cy + r1, start=a, extent=ext_each,
                                  fill="#c47a3a", outline="#fbfbfb", style=tk.PIESLICE,
                                  dash=(3, 2), tags=("arc", "m:" + b))
                    a += ext_each
            u1 = put_sectors(pars, 90, 270, UP)
            ring2(d1, down, DOWN)                  # снаружи — второе кольцо
            ring2(u1, up, UP)
            cv.create_oval(cx - r0, cy - r0, cx + r0, cy + r0, fill="#4a7fb5",
                           outline="#2f5f8f", width=2)
            nm = root_m if len(root_m) <= 14 else root_m[:13] + "…"
            cv.create_text(cx, cy, text=nm, font=("Segoe UI", 10, "bold"), fill="#ffffff",
                           width=int(r0 * 1.7))
            cv.config(scrollregion=cv.bbox("all"))
            rz_sum.config(text="«%s»: состав (1-й ур.) %d · входимость %d · оснастка %d · "
                               "клик по дуге = перейти, «← Назад» — назад"
                          % (root_m, len(kids), len(pars), len(mfg)))
        except Exception as e:                      # вкладка не должна ронять окно
            try:
                rz_sum.config(text="роза не построена: %s" % e)
            except Exception:
                pass

    def _bottom_render():
        """Наполнить АКТИВНУЮ вкладку нижнего окна выбранной моделью (или автосводкой)."""
        model = _last["model"]
        try:
            sel = lnb.select()
        except Exception:
            sel = ""
        # сравниваем по САМОМУ виджету (а не по номеру вкладки) — порядок вкладок может меняться
        if sel == str(lprop):
            # 04.10.2026: «Свойства детали» — площадь, ТТ, параметры, чертежи
            try:
                _prop_show(model)
            except Exception as e:      # вкладка не должна ронять всё окно
                ptv.delete(*ptv.get_children())
                ptv.insert("", "end", values=("Ошибка разбора",
                                               "%s: %s" % (type(e).__name__, e)))
                lpsum.config(text="не удалось показать свойства: %s" % e)
            return
        if sel == str(ltext):           # 07.10.2026: полное дерево связей (узлы кликабельны)
            _text_tree_show()
            return
        if sel == str(lhist):           # 07.10.2026: история правок всех файлов изделия
            _hist_show(model)
            return
        if sel == str(lgr):             # 09.10.2026 (V85): «Граф» — карта родословной выбранной модели
            _graph_show()
            return
        if sel == str(lroz):            # V94: «Роза» — sunburst предмета низа (вкладка)
            _roza_show(model)
            return
        if not model:
            if sel == str(llinks):
                ltv2.delete(*ltv2.get_children())
                _LLINKS.clear()
                lsum2.config(text="выбери что-либо в ЛЮБОЙ вкладке сверху — связи построятся сами")
            else:
                live_auto()
            return
        if sel == str(llinks):
            try:
                _prod_show(model)        # «Дерево производства» держим готовым — при переходе на вкладку не будет пусто
            except Exception:
                pass
            _links_show(model)
        else:
            _prod_show(model)

    def _bottom_show(model, pick=False):
        """Показать в НИЖНЕМ окне связи модели. Зовут вкладки СВЕРХУ (pick=True) и переходы внизу."""
        model = eng.stem(model or "")
        _last["model"] = model
        if pick:
            _last["pick"] = model     # 08.10.2026: строка, выбранная ВВЕРХУ, — к ней возвращает кнопка
        _last.pop("lroot", None)
        try:                          # 08.10.2026: строка над нижним окном — что именно показывает низ
            _txt = ("низ показывает: %s" % model) if model else ""
            if model and not pick and _last.get("pick") and _last.get("pick") != model:
                _txt += "   (переход; кнопка вернёт к верхнему выбору)"
            lsubj.config(text=_txt)
        except Exception:
            pass
        _bottom_render()
        _nav_record(model)                     # V83: история для кнопок ← →
        _nav_state()

    def _goto_model(m):
        """08.10.2026: ДВОЙНОЙ клик по детали в нижнем окне = перестроить низ на неё (как выбор сверху)."""
        if m:
            _bottom_show(m)

    def _return_to_pick():
        """08.10.2026: «Вернуться к выбранному» — предмет низа = строка, выбранная в ВЕРХНЕМ окне."""
        m = _last.get("pick") or _last.get("model")
        if m:
            _bottom_show(m)

    def _genealogy_open():
        """V87: кнопка «Родословная» — отдельное окно родословной предмета низа (одно окно на модель)."""
        m = _last.get("lroot") or _last.get("model") or ""
        if not m:
            lsubj.config(text="нет выбранной модели — окно «Родословная» не открыть")
            return
        GenealogyWindow.open(root, m, settings=settings,
                             status=lambda s: lsubj.config(text=s))

    def _pdm_console():
        """V100: «PDM-Консоль» — собрать HTML-граф из базы и открыть в браузере.

        Работает автономно (0 CDN). Собирает `plm_graph.py`; готовый файл —
        `CREO_GRAPH.html` рядом с инструментом.
        """
        try:
            import plm_graph
        except Exception as e:                       # noqa: BLE001
            lsubj.config(text="PDM-Консоль: модуль plm_graph недоступен (%s)" % e)
            return
        # V103 (24.10.2026) ЛЕНИВО: сборку ведём В ФОНЕ — окно не замирает на время сбора
        # (раньше plm_graph.main() блокировал главный поток: данные + превью до 120 с).
        # V107: на время сборки включён ИНДИКАТОР РАБОТЫ (крутилка + фаза).
        lsubj.config(text="PDM-Консоль: собираю граф из базы (в фоне, окно свободно)…")
        try:
            work_start("строю HTML-граф (превью могут читаться долго)…")
        except Exception:
            pass

        def _work():
            try:
                rc = plm_graph.main()
            except Exception as e:                   # noqa: BLE001
                try:
                    err = str(e)
                    root.after(0, lambda: work_stop("PDM-Консоль: ошибка — %s" % err))
                except Exception:
                    pass
                return

            def _done():
                if rc:
                    work_stop("PDM-Консоль: нет данных — сначала просканируйте базу")
                else:
                    work_stop("PDM-Консоль: открылась в браузере (%s)" % plm_graph.DST)
                try:
                    lsubj.config(text=lbl.cget("text"))
                except Exception:
                    pass
            try:
                root.after(0, _done)
            except Exception:
                pass

        threading.Thread(target=_work, daemon=True).start()

    def _nav_record(model):
        """V83: запись истории переходов низа (кнопки ← →). Пустые/повторы не пишем, lock пропускаем."""
        if not model or _last.get("nav_lock"):
            return
        nav = _last.setdefault("nav", [])
        i = _last.get("nav_i", -1)
        if 0 <= i < len(nav) and nav[i] == model:
            return                            # уже здесь — дубликат не нужен
        del nav[i + 1:]                       # новая ветка — «вперёд» отрезаем
        nav.append(model)
        if len(nav) > 200:
            del nav[:-200]                    # ограничитель истории
        _last["nav_i"] = len(nav) - 1

    def _nav_state():
        """V83: доступность кнопок ← → (зовётся после каждого показа)."""
        try:
            nav = _last.get("nav") or []
            i = _last.get("nav_i", -1)
            btn_back.state(["!disabled"] if i > 0 else ["disabled"])
            btn_fwd.state(["!disabled"] if 0 <= i < len(nav) - 1 else ["disabled"])
        except Exception:
            pass

    def _nav_show(m):
        """V83: показ из истории — сам в историю НЕ пишется (nav_lock)."""
        _last["nav_lock"] = True
        try:
            _bottom_show(m)
        finally:
            _last["nav_lock"] = False
            _nav_state()

    def _nav_back():
        """V83: ← назад по истории переходов."""
        nav = _last.get("nav") or []
        i = _last.get("nav_i", -1)
        if i > 0:
            _last["nav_i"] = i - 1
            _nav_show(nav[i - 1])

    def _nav_fwd():
        """V83: → вперёд по истории переходов."""
        nav = _last.get("nav") or []
        i = _last.get("nav_i", -1)
        if 0 <= i < len(nav) - 1:
            _last["nav_i"] = i + 1
            _nav_show(nav[i + 1])

    def _goto_entry(ev=None):
        """V83: поле «Перейти к модели» — Enter/кнопка = переход низа (как двойной клик)."""
        m = eng.stem((e_goto.get() or "").strip())
        if not m:
            return
        try:
            known = bool(eng.models_info([m]).get(m)) or bool(eng.plm_children(m))
        except Exception:
            known = True                      # сбой проверки не должен блокировать переход
        if not known:
            try:
                lsubj.config(text="не найдено в базе: %s" % m)
            except Exception:
                pass
            return
        _goto_model(m)

    def _goto_node(tree_widget, registry, event=None):
        """07.10.2026/08.10.2026: переход по узлу нижнего дерева на ДВОЙНОЙ клик (узел берём под курсором)."""
        try:
            node = tree_widget.identify_row(event.y) if event is not None else tree_widget.focus()
        except Exception:
            node = tree_widget.focus()
        rec = registry.get(node)
        m = rec[0] if isinstance(rec, tuple) else rec
        if not m:
            # V81 (08.10.2026): узла может НЕТЬ в реестре (входит-в / MFG / заготовка / корень) —
            # модель берём из 1-й колонки values строки; заглушки («—», пусто) никуда не ведут.
            try:
                vals = tree_widget.item(node, "values")
            except Exception:
                vals = ()
            cand = ((vals[1] if len(vals) > 1 else "") or "").strip()
            m = "" if cand in ("", "—", "-") else cand
        if m:
            _bottom_show(m)

    lnb.bind("<<NotebookTabChanged>>", lambda ev: _bottom_render())

    def live_tree(event=None):
        """ОНЛАЙН по выбранной строке ТАБЛИЦЫ: состав ВНИЗ и ВСЕ сборки ВВЕРХ."""
        sel = tree.selection()
        row = _ROWS.get(sel[0]) if sel else None
        if not row:
            live_auto()
            return
        p = row.get("_path") or ""
        _last["pick_path"] = p
        _last["pick_ext"] = os.path.splitext(p)[1].lower() if p else ""
        _bottom_show(eng.stem(os.path.basename(p)) if p else "", pick=True)

    tree.bind("<<TreeviewSelect>>", live_tree)

    def expl_live(event=None):
        """Выбор в ПРОВОДНИКЕ → нижнее окно (выбран файл → связи его модели)."""
        p = _EFILE.get(eview.focus())
        if p:
            _bottom_show(eng.stem(os.path.basename(p)), pick=True)

    eview.bind("<<TreeviewSelect>>", expl_live)

    def tree_live(event=None):
        """Выбор в ДЕРЕВЕ → нижнее окно (узел → связи его модели)."""
        sel = tview.focus()
        if not sel:
            return
        txt = (tview.item(sel, "text") or "").strip()
        m = eng.stem(txt.split()[0]) if txt else ""
        if m:
            _bottom_show(m, pick=True)

    tview.bind("<<TreeviewSelect>>", tree_live)
    _plm_extra.update({"ltv": ltv, "ltv2": ltv2, "lnb": lnb, "live_tree": live_tree,
                       "live_auto": live_auto, "bottom_show": _bottom_show})   # для самопроверки

    _auto = {"done": False}

    def on_tab(ev=None):
        """При входе на вкладку: «Дерево» — список верхних сборок; «Обзор» — сводка по базе."""
        try:
            if nb.index(nb.select()) == 1 and not _auto["done"]:
                _auto["done"] = True
                fill_tree_view()              # свёрнутый вид: корень + верхние сборки
        except Exception:
            pass
        try:                                  # V88: «Обзор» — сводка по всей базе (кэш; кнопка = force)
            if nb.select() == str(lov):
                _overview_show()
        except Exception:
            pass
        try:                                  # V91: «Карта» — treemap базы (кэш; кнопка = force)
            if nb.select() == str(tab_map):
                _map_show()
        except Exception:
            pass
        try:                                  # V95: «Река» — таймлайн правок (кэш)
            if nb.select() == str(tab_river):
                _river_show()
        except Exception:
            pass

    # ══ V266 (wave 2, P9): вкладка «⚙ Настройки» — аккордеон по группам SETTINGS_SPEC ══
    tab_settings = ttk.Frame(nb, padding=4)
    nb.add(tab_settings, text=" ⚙ Настройки ")
    import plm_settings as _ps
    s_order = ["ПУТИ", "СКАН", "РАСПИСАНИЕ", "ПОКАЗ", "СБОРКА", "ПРЕВЬЮ",
               "ПАРАМЕТРЫ", "СТОЛБЦЫ", "БАЗА", "ЛОГ"]
    s_canvas = tk.Canvas(tab_settings, highlightthickness=0, bg="#fbfbfb")
    s_scroll = ttk.Scrollbar(tab_settings, orient="vertical", command=s_canvas.yview)
    sbtns = ttk.Frame(tab_settings, padding=(4, 4))
    sbtns.pack(side="bottom", fill="x")
    s_scroll.pack(side="right", fill="y")
    s_canvas.pack(side="left", fill="both", expand=True)
    s_canvas.configure(yscrollcommand=s_scroll.set)
    s_canvas.bind("<MouseWheel>", lambda ev: s_canvas.yview_scroll(
        int(-1 * (ev.delta / 120)), "units"))
    sbox = ttk.Frame(s_canvas, padding=6)
    s_canvas.create_window((0, 0), window=sbox, anchor="nw")
    sbox.bind("<Configure>", lambda e: s_canvas.configure(scrollregion=s_canvas.bbox("all")))
    sgroups = {}
    sget = {}

    def _sstore(key):
        return key   # V266: алиаса `scan_roots` нет — единый ключ реестра `folders`

    def _sgopen(g, on):
        hdr, cont, n = sgroups[g]
        if on:
            cont.pack(fill="x", pady=(0, 4))
            hdr.config(text="📂 %s (%d параметров)" % (g, n))
        else:
            try:
                cont.pack_forget()
            except Exception:
                pass
            hdr.config(text="📁 %s (%d параметров)" % (g, n))

    def _sgonly(g):
        for g0 in sgroups:
            _sgopen(g0, g0 == g)

    def _sgclick(g):
        if sgroups[g][1].winfo_ismapped():
            for g0 in sgroups:
                _sgopen(g0, False)
        else:
            _sgonly(g)

    def _sfield(key, lab, typ, lo, hi, parent):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=1)
        ttk.Label(row, text=lab, wraplength=280, justify="left").pack(side="left")
        cur = settings.get(_sstore(key))
        if typ == "list":
            ents = []

            def addent(v=""):
                ln = ttk.Frame(parent)
                ln.pack(fill="x")
                e = ttk.Entry(ln, width=34)
                e.insert(0, str(v or ""))
                e.pack(side="left")
                ttk.Button(ln, text="−", width=2,
                           command=lambda ln=ln, e=e: (ln.destroy(), ents.remove(e))).pack(side="left")
                ents.append(e)
            ttk.Button(row, text="＋", width=2, command=lambda: addent("")).pack(side="left")
            for v0 in (cur or []):
                addent(v0)
            sget[key] = lambda: [str(e.get()).strip() for e in ents if str(e.get()).strip()]
            return
        if typ == "special":
            if key == "mirror_keep":
                var = tk.StringVar(value=str(int(cur or 3)))
                ttk.Spinbox(row, from_=1, to=50, width=4, textvariable=var).pack(side="left")
                sget[key] = lambda: max(1, min(50, int(var.get() or 3)))
            elif key == "mirror_full_only":
                var = tk.BooleanVar(value=bool(True if cur is None else cur))
                ttk.Checkbutton(row, text="зеркалить только после полного скана",
                                variable=var).pack(side="left")
                ttk.Button(row, text="Скопир. базу в зеркала сейчас",
                           command=mirror_now).pack(side="left", padx=6)
                sget[key] = lambda: bool(var.get())
            elif key == "config_pro":
                var = tk.StringVar(value=str(cur or ""))
                ttk.Entry(row, width=26, textvariable=var).pack(side="left")
                ttk.Button(row, text="файл…", width=6, command=lambda v=var:
                           v.set(filedialog.askopenfilename() or v.get())).pack(side="left")
                sget[key] = lambda: str(var.get()).strip()
            elif key in ("db_dir", "purge_backup_dir"):
                var = tk.StringVar(value=str(cur or ""))
                ttk.Entry(row, width=26, textvariable=var).pack(side="left")
                ttk.Button(row, text="папка…", width=7, command=lambda v=var:
                           v.set(filedialog.askdirectory() or v.get())).pack(side="left")
                sget[key] = lambda: str(var.get()).strip()
            return
        dflt = _ps.DEFAULT_SETTINGS.get(key, "")
        if typ == "bool":
            var = tk.BooleanVar(value=bool(cur if cur is not None else dflt))
            ttk.Checkbutton(row, text="да", variable=var).pack(side="left")
            sget[key] = lambda: bool(var.get())
            return
        var = tk.StringVar(value=str(cur if cur not in (None, "") else dflt))
        if typ == "choice":
            ttk.Combobox(row, width=12, values=list(lo or []), textvariable=var).pack(side="left")
            sget[key] = lambda: str(var.get()).strip()
        elif typ == "int":
            ttk.Spinbox(row, from_=int(lo or 0), to=int(hi or 10 ** 9), width=8,
                        textvariable=var).pack(side="left")
            sget[key] = lambda: max(int(lo or 0), min(int(hi or 10 ** 9), int(var.get() or lo or 0)))
        elif typ == "float":
            ttk.Entry(row, width=10, textvariable=var).pack(side="left")
            sget[key] = lambda: float(var.get() or 0)
        else:
            ttk.Entry(row, width=26, textvariable=var).pack(side="left")
            sget[key] = lambda: str(var.get()).strip()

    def mirror_now():
        # тот же путь, что в plm_paths_window.copy_now: engine.mirror_published(active_db())
        import engine as _e
        try:
            settings_apply()
            src = _e.active_db()
            if not os.path.isfile(src):
                messagebox.showinfo("Зеркала", "нечего копировать: базы ещё нет")
                return
            done = _e.mirror_published(src)
            messagebox.showinfo("Зеркала", ("скопировано в %d зеркал" % len(done)) if done
                                else "зеркала не заданы (группа ПУТИ)")
        except Exception as ex:
            messagebox.showwarning("Зеркала", "не удалось: %s" % ex)

    def settings_apply():
        for key, get in sget.items():
            try:
                v = get()
            except Exception:
                continue
            ent = _ps.spec_entry(key)
            typ = ent[3] if ent else None
            if typ == "int" and not isinstance(v, int):
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    continue
            if isinstance(v, str) and key in _ps.PATH_KEYS:
                v = _ps.norm_path(v)
            settings[_sstore(key)] = v
        if not save_settings_file(settings):
            messagebox.showwarning("Настройки", "не сохранено (смотри лог)")
            return
        try:
            sync_left()
            pull_paths()
            redraw()
        except Exception as e:
            messagebox.showwarning("Настройки", "сохранено, но панели не обновились: %s" % e)

    def settings_reset():
        if not messagebox.askyesno("Сброс", "СБРОСИТЬ все настройки к умолчаниям?"):
            return
        settings.clear()
        settings.update(dict(_ps.DEFAULT_SETTINGS))
        _sbuild()
        settings_apply()

    def _sbuild():
        for w in sbox.winfo_children():
            w.destroy()
        sgroups.clear()
        sget.clear()
        for g in s_order:
            n = sum(1 for it in _ps.SETTINGS_SPEC if it[0] == g)
            hdr = ttk.Label(sbox, text="📁 %s (%d параметров)" % (g, n),
                            font=("", 10, "bold"), cursor="hand2")
            hdr.pack(fill="x", pady=(4, 0))
            hdr.bind("<Button-1>", lambda ev, g=g: _sgclick(g))
            cont = ttk.Frame(sbox)
            sgroups[g] = (hdr, cont, n)
            for (g0, key, lab, typ, lo, hi) in _ps.SETTINGS_SPEC:
                if g0 == g:
                    _sfield(key, lab, typ, lo, hi, cont)
        _sgonly("ПУТИ")

    ttk.Button(sbtns, text="Сохранить и применить", command=settings_apply).pack(side="left", padx=4)
    ttk.Button(sbtns, text="Сбросить к умолчаниям", command=settings_reset).pack(side="left", padx=4)
    _sbuild()

    nb.bind("<<NotebookTabChanged>>", on_tab)

    def sort_key(r, col):
        v = r.get(col, "")
        if col in ("Записей", "Ревизия"):
            try:
                return (0, int(v))
            except (TypeError, ValueError):
                return (1, 0)
        if col == "Объём, мм³":
            try:
                return (0, float(v))
            except (TypeError, ValueError):
                return (1, 0.0)
        if col == "Дата":
            d = parse_dt(v)
            return (0, d.timestamp()) if d else (1, 0)
        if col == "Создан":
            return (0, float(r.get("_created_ts") or 0))
        if col == "Изменён":
            return (0, float(r.get("_mtime_ts") or 0))
        return (0, str(v).lower())

    def set_sort(col):
        if sort_state["col"] == col:
            sort_state["desc"] = not sort_state["desc"]
        else:
            sort_state["col"], sort_state["desc"] = col, False
        redraw()

    # V106: фильтр по базе идёт В ФОНЕ — иначе на большой базе окно «вешало» на время запроса.
    _flt = {"seq": 0}

    def _show_val(r, c):
        """Значение ячейки для ПОКАЗА (V144): колонку «Файл» расшифровываем, если имя кодами.

        🔴 Владелец: «вместо имени файла выводит не понять что» — литейщики назвали файлы
        UTF-16-кодами (`_x2_043304300439043a0430_x0__x` = `_X2_гайка_X0__X`). В БАЗЕ имя верное,
        показываем «Код → Расшифровка» (данные не подменяем).
        """
        v = r.get(c, "")
        if c == "Файл" or c == "Модель":
            try:
                import plm_links as _L
                return _L.pretty_name(v)
            except Exception:
                return v
        return v

    def _fill_rows(rows, tail, keep):
        """Вставка строк в таблицу (в главном потоке — Tk не любит чужие потоки)."""
        rows.sort(key=lambda r: sort_key(r, sort_state["col"]), reverse=sort_state["desc"])
        shown[:] = rows
        tree.delete(*tree.get_children())
        for r in rows:
            tree.insert("", "end", iid=row_uid(r), values=[_show_val(r, c) for c in cols])
        for c in cols:
            mark = "  ▼" if (sort_state["col"] == c and sort_state["desc"]) else \
                   ("  ▲" if sort_state["col"] == c else "")
            tree.heading(c, text=c + mark)
        lbl.config(text="показано %d%s" % (len(rows), tail))
        if keep and keep in tree.get_children():
            tree.selection_set(keep)          # выбор сохраняется при сортировке/фильтре
        try:
            live_tree()                       # низ всегда следует за выбором (иначе — общее дерево)
        except Exception:
            pass

    def redraw():
        pat = e_filter.get().strip()
        prev = tree.selection()
        keep = prev[0] if prev else ""
        if not pat:
            rows = list(rows_all)
            _fill_rows(rows, " из %d загруженных" % len(rows_all), keep)
            return
        # ФИЛЬТР — по ВСЕЙ базе, но В ФОНЕ: окно остаётся живым, в статусе «ищу…».
        # V107: пока идёт поиск — крутится индикатор работы (владелец: «нет индикатора»).
        _flt["seq"] += 1
        my = _flt["seq"]
        work_start("ищу по базе: %s" % pat)
        lbl.config(text="ищу по базе: %s …" % pat)

        def work():
            try:
                rows, hits, mode = db_search_rows(pat.split(),
                                                  int(settings.get("show_limit") or 50000))
                rts = [r for r in roots_of(e_folder.get(), e_folder2.get()) if os.path.isdir(r)]
                in_r = sum(1 for r in rows if path_under(r["_path"], rts)) if rts else len(rows)
                tail = (" · по фильтру %d (слова: %s) · в папках окна %d, вне папок %d%s"
                        % (hits, mode, in_r, len(rows) - in_r,
                           (" · показаны первые %d — уточните слова" % len(rows))
                           if hits > len(rows) else ""))
            except Exception as ex:              # noqa: BLE001
                rows, tail = [], " · ошибка поиска: %s" % ex

            def apply():
                if my != _flt["seq"]:            # пришёл более новый запрос — этот не рисуем
                    return
                _fill_rows(rows, tail, keep)
                work_stop()                      # V107: поиск закончен — индикатор выключить
            try:
                root.after(0, apply)
            except Exception:
                pass

        threading.Thread(target=work, daemon=True).start()

    def rebuild_tree():
        nonlocal tree
        tree.destroy()
        tree = make_tree()
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        vsb.configure(command=tree.yview)
        hsb.configure(command=tree.xview)
        tree.grid(row=0, column=0, sticky="nsew")
        tree.bind("<Double-1>", lambda e: show_history())
        redraw()

    root._plm = {"redraw": redraw, "rebuild": rebuild_tree, "tree": lambda: tree,
                 "set_sort": set_sort, "rows_map": lambda: _ROWS, **_plm_extra}

    def show_readme():
        w = getattr(root, "_readme_win", None)
        if w is not None and w.winfo_exists():
            w.deiconify()
            w.lift()
            w.focus_force()
            return
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.md"),
                      "r", encoding="utf-8") as f:
                text = f.read()
        except Exception as e:
            lbl.config(text="README не прочитан: %s" % e)
            return
        win = tk.Toplevel(root)
        root._readme_win = win
        win.title("README — PLM Reader")
        win.geometry("900x680")
        t = tk.Text(win, wrap="word", font=("Consolas", 9))
        t.pack(fill="both", expand=True)
        t.insert("1.0", text)

    def unlock_base():
        """V159: принудительно снять ЗАМОК скана (прошлый процесс упал/закрыт крестиком).

        Показывает, КТО держал замок, и снимает после подтверждения — иначе владелец навсегда
        видит «идёт скан на <машина>» и не может запустить новый скан.
        """
        try:
            import engine as eng
            busy, txt = eng.lock_status()
        except Exception as e:      # noqa: BLE001
            messagebox.showwarning("Замок", "Не удалось прочитать замок: %s" % e)
            return
        if not busy:
            messagebox.showinfo("Замок", "Замка нет — скан не идёт, можно запускать.")
            return
        if not messagebox.askyesno("Замок",
                                   "%s.\n\nСнять замок принудительно?\n"
                                   "(нужно только если тот скан давно не идёт)" % txt):
            return
        try:
            import engine as eng
            was, who = eng.lock_force_release()
            lbl.config(text="замок снят (держал: %s)" % (who or "—"))
            messagebox.showinfo("Замок", "Замок снят.\nДержал: %s" % (who or "—"))
        except Exception as e:      # noqa: BLE001
            messagebox.showwarning("Замок", "Не удалось снять: %s" % e)

    def check_base():
        """Быстро: актуальна база или нужен скан (обход+stat, БЕЗ чтения файлов)."""
        lbl.config(text="проверяю актуальность базы…")
        try:
            work_start("проверяю базу (обход склада)…")     # V107: индикатор
        except Exception:
            pass

        def work():
            try:
                import engine as eng
                # V118: проверка идёт ТЕМИ ЖЕ правилами, что скан (иначе вечный «НУЖЕН СКАН»)
                r = eng.do_check(exclude=exclude_list(settings.get("exclude")),
                                 latest_only=bool(settings.get("latest_only", True)),
                                 recurse=bool(settings.get("recurse", True)),
                                 max_mb=float(settings.get("max_size_mb", 24)))
            except Exception as e:
                try:
                    err = str(e)
                    root.after(0, lambda: work_stop("проверка не удалась: %s" % err))
                except Exception:
                    pass
                return
            try:
                def _done():
                    work_stop()
                    show_check(r)
                root.after(0, _done)
            except Exception:
                pass                    # окно уже закрыто — молча


        threading.Thread(target=work, daemon=True).start()

    def show_check(r):
        _p = r.get("purged", 0)
        _tail = ("  ·  старые версии после Purge: %d — норма" % _p) if _p else ""
        _gone = r.get("gone", 0)
        if r.get("need"):
            lbl.config(text="НУЖЕН СКАН: новых %d · изменённых %d (%.1f с)%s"
                       % (r["new"], r["mod"], r["secs"], _tail))
        else:
            # V118: «пропало» больше НЕ требует скана (это устаревшие записи, скан их лишь уберёт).
            _g = ("  ·  устаревших записей (нет на диске): %d — уйдут при скане" % _gone) if _gone else ""
            lbl.config(text="БАЗА АКТУАЛЬНА: изделий %d (файлов на диске %d, с копиями версий), "
                            "изменений нет (%.1f с)%s%s"
                       % (r.get("models", r["total"]), r["total"], r["secs"], _tail, _g))
        log_line("check: %s" % r.get("verdict", ""))

    def load_base(limit=None, first=False):
        """Показать базу БЕЗ чтения файлов: строки паспортов из plm_reader.db.

        V103 (24.10.2026) ЛЕНИВО: `first=True` — показать ПЕРВУЮ ПОРЦИЮ сразу и добрать
        остаток в фоне (окно не ждёт). `first=False` — как раньше, всё за раз.
        """
        if not limit:
            limit = int(settings.get("show_limit") or 50000)   # лимит показа — из настройки «ПОКАЗ строк»
        roots = [r for r in roots_of(e_folder.get(), e_folder2.get()) if os.path.isdir(r)]
        where = " + ".join(roots) if roots else "вся база"
        CHUNK = int(settings.get("lazy_first_chunk") or 1500)  # первая порция (настройка)
        if not first or limit <= CHUNK:
            rows_all.clear()
            tree.delete(*tree.get_children())
            rows_all.extend(db_rows(roots or None, limit))
            redraw()
            tot = db_total(roots or None)
            lbl.config(text="из базы: показано %d из %d (%s)" % (len(rows_all), tot, where))
            log_line("base: показано %d из %d (%s)" % (len(rows_all), tot, where))
            return

        # --- ЛЕНИВО: первая порция сразу, остаток — в фоне ---
        rows_all.clear()
        tree.delete(*tree.get_children())
        rows_all.extend(db_rows(roots or None, CHUNK))
        redraw()
        lbl.config(text="из базы: показано %d — догружаю остальное… (%s)" % (len(rows_all), where))

        def _rest():
            try:
                more = db_rows(roots or None, limit)[CHUNK:]
            except Exception:
                more = []

            def _apply():
                if not more:
                    return
                known = {r.get("_path") for r in rows_all}
                rows_all.extend(r for r in more if r.get("_path") not in known)
                redraw()
                tot = db_total(roots or None)
                lbl.config(text="из базы: показано %d из %d (%s)"
                           % (len(rows_all), tot, where))
                log_line("base: показано %d из %d (%s)" % (len(rows_all), tot, where))
            try:
                root.after(0, _apply)
            except Exception:
                pass

        threading.Thread(target=_rest, daemon=True).start()

    def _active_stamp():
        """Отпечаток активной базы (имя+время) — по нему замечаем публикацию другого ПК."""
        try:
            p = _active_db_file()
            return "%s|%d" % (os.path.basename(p), int(os.path.getmtime(p)))
        except Exception:
            return ""

    def refresh_from_db(reason=None, stamp=None):
        """Перечитать таблицу из СВЕЖАЙШЕЙ базы (фильтр и выделение сохраняются)."""
        if getattr(root, "_plm_scan_active", False) or getattr(root, "_plm_refreshing", False):
            return
        root._plm_refreshing = True
        try:
            sel = tree.selection()
            keep = sel[0] if sel else ""
            load_base()
            if keep and keep in tree.get_children():
                try:
                    tree.selection_set(keep)
                except Exception:
                    pass
            root._plm_db_stamp = stamp if stamp is not None else _active_stamp()
            if reason:
                lbl.config(text=reason)
            # 🔴 V216: база перечитана — кэш «Реки» устарел; если вкладка открыта, обновить сразу.
            try:
                _last.pop("rv_sig", None)
                if nb.select() == str(tab_river):
                    _river_show(True)
            except Exception:
                pass
        finally:
            root._plm_refreshing = False

    def watch_db():
        """Раз в 15 с: не появилась ли на складе более свежая база (её мог опубликовать и этот ПК)."""
        try:
            enabled = bool(var_auto.get())
        except Exception:
            enabled = True
        if enabled and not getattr(root, "_plm_scan_active", False):
            def work():
                st = _active_stamp()
                if st and st != getattr(root, "_plm_db_stamp", None):
                    try:
                        # 🔴 V143.1: БЫЛО «база обновлена на другой машине» — это ДОГАДКА о причине
                        # (владелец: «внизу все также „база обновлена на другой машине“ — но её
                        # нет, фрезер4 — мой комп»). Отпечаток меняется и от СВОЕГО скана, и от
                        # публикации с любого ПК. Теперь сообщаем только ФАКТ + имя свежей базы.
                        _nm = (st or "").split("|")[0]
                        root.after(0, lambda: refresh_from_db(
                            "база обновилась на складе — таблица перечитана (%s)" % _nm, st))
                    except Exception:
                        pass
            try:
                threading.Thread(target=work, daemon=True).start()
            except Exception:
                pass
        root.after(15000, watch_db)

    ALL_FIELDS = ["Файл", "Обозначение", "Наименование", "Материал", "Объём, мм³", "Тип",
                  "Роль", "Родитель", "Записей", "Версий", "Ревизия", "Дата",
                  "Создан", "Изменён", "Пользователь", "Версия Creo", "Габарит, мм"]

    def save_settings():
        save_settings_file(settings)                    # атомарная запись; ошибка — в лог

    def save_ui():
        """Собрать в настройки то, что на экране, и сохранить (зовётся при закрытии окна)."""
        try:
            # 🔴 V161: `"full"` тут БОЛЬШЕ НЕ ПИШЕТСЯ — режим задаёт кнопка, а не настройка.
            # Если писать, значение «залипнет» и следующий запуск будет полным сканом.
            settings.update({"max_size_mb": float(e_max.get() or 0),
                             "recurse": var_rec.get(), "latest_only": var_lat.get(),
                             "depth": int(e_depth.get() or 0), "purge_keep": int(e_keep.get() or 2),
                             "auto_refresh": var_auto.get()})
            # 🔴 V216: «Река» — ЗАПОМНИТЬ её панель. Раньше эти ключи НЕ сохранялись, и при
            # перезапуске окна шаг/периоды/топ/«+ новые» сбрасывались на дефолты реестра.
            try:
                settings.update({"river_step": rv_step.get(),
                                 "river_periods": int(rv_back.get() or 0),
                                 "river_top": int(rv_top.get() or 10),
                                 "river_new": bool(rv_new.instate(["selected"]))})
            except Exception:
                pass
            settings.pop("full", None)
        except Exception:
            pass
        save_settings_file(settings)

    def on_close():
        save_ui()
        try:
            root.destroy()
        except Exception:
            pass

    root.protocol("WM_DELETE_WINDOW", on_close)

    if os.environ.get("PLM_SELFCHECK"):        # самопроверка вида: ключевые кнопки видны и внутри окна
        def _selfcheck():
            try:
                root.update_idletasks()
                w, h = root.winfo_width(), root.winfo_height()
                bad = []
                for name, wdg in (("Пути…", btn_paths), ("Показывать", sp_limit), ("Сканировать", btn),
                                  ("Стоп", b_stop), ("Актуально?", b_check),
                                  ("Purge-ПЛАН", b_purge_plan), ("Purge-бэкап", b_purge_run)):
                    vis = wdg.winfo_ismapped()
                    x = wdg.winfo_rootx() - root.winfo_rootx()
                    y = wdg.winfo_rooty() - root.winfo_rooty()
                    if not vis or not (0 <= x < w and 0 <= y < h):
                        bad.append("%s(vis=%s,%d,%d)" % (name, vis, x, y))
                log_line("selfcheck: окно %dx%d, проверено виджетов 7, скрыто/вне окна: %s"
                         % (w, h, ", ".join(bad) if bad else "нет"))
                log_line("selfcheck: лимит=%s | %s | %s"
                         % (sp_limit.get(), lbl_p.cget("text").replace("\n", " | ")[:80],
                            lbl_e.cget("text").replace("\n", " | ")[:80]))
                tabs = nb.tabs()
                bad_tabs = []
                for t in tabs:
                    nb.select(t)
                    root.update_idletasks()
                    if not ltv.winfo_ismapped():
                        bad_tabs.append(nb.tab(t, "text").strip())
                log_line("selfcheck: нижнее дерево производства видно на вкладках: %s"
                         % (("НЕТ на: " + ", ".join(bad_tabs)) if bad_tabs
                            else "все %d" % len(tabs)))
                log_line("selfcheck: полоса низа — lpane(%s,h=%d) liv(%s,h=%d) ltv(%s,h=%d)"
                         % (lpane.winfo_ismapped(), lpane.winfo_height(),
                            liv.winfo_ismapped(), liv.winfo_height(),
                            ltv.winfo_ismapped(), ltv.winfo_height()))
                log_line("selfcheck: нижний ноутбук — вкладок %d, активна «%s», ltv2(h=%d)"
                         % (len(lnb.tabs()), lnb.tab(lnb.select(), "text").strip(),
                            ltv2.winfo_height()))
                if os.environ.get("PLM_SELFCHECK") == "2":     # проверка кнопки ПУРГЕ: ПЛАН целиком
                    try:
                        purge_show()
                        log_line("selfcheck: ПУРГЕ ПЛАН выполнен — окно плана открыто")
                    except Exception as e:
                        log_line("selfcheck: ПУРГЕ ПЛАН упал: %s" % e)
                nb.select(tab_river)             # V97: после самопроверки — на стартовую «Реку»
            except Exception as e:
                log_line("selfcheck: ошибка %s" % e)
        root.after(1500, _selfcheck)
    # ==== V97: стартовые вкладки — сверху «Река», снизу «Граф» ====
    try:
        nb.select(tab_river)
        lnb.select(lgr)
    except Exception:
        pass

    def _startup_top_model():
        """V98: сразу показать «Граф» рекордсмена недели из «Реки» (фолбэк — крупнейшая сборка)."""
        try:
            m = ""
            streams = _last.get("rv_streams") or []    # река уже посчитана при входе на вкладку
            if streams and streams[0][0]:
                m = streams[0][0]                      # первый поток = больше всего правок за неделю
            if not m:
                con = eng.connect()
                try:
                    row = con.execute("SELECT parent, COUNT(*) AS c FROM links WHERE parent != '' "
                                      "GROUP BY parent ORDER BY c DESC, parent LIMIT 1").fetchone()
                finally:
                    con.close()
                m = row[0] if row else ""
            if m:
                _bottom_show(m, pick=True)             # выбор сверху: низ строится, навигация пишется
        except Exception as exc:                # plm-5: тихий пропуск → журнал
            log_line("toolwin startup_top_model: %s" % exc, "ERROR")

    root.after(300, _startup_top_model)             # дать окну разложиться перед первой картой

    def split_list(s):
        return [x.strip() for x in (s or "").replace(";", ",").split(",") if x.strip()]

    def choose_columns():
        win = tk.Toplevel(root)
        win.title("Столбцы и параметры — сохраняются в настройках")
        win.geometry("780x600")
        ttk.Label(win, text="Какие столбцы показывать («Файл» — всегда первый):").pack(anchor="w", padx=8, pady=(8, 0))
        box = ttk.Frame(win, padding=8)
        box.pack(fill="x")
        vars_ = {}
        for i, f in enumerate(ALL_FIELDS):
            vars_[f] = tk.BooleanVar(value=f in cols)
            cb = ttk.Checkbutton(box, text=f, variable=vars_[f])
            cb.grid(row=i // 3, column=i % 3, sticky="w", padx=6, pady=2)
            if f == "Файл":
                cb.state(["disabled"])
        pf = ttk.Frame(win, padding=8)
        pf.pack(fill="x")
        ttk.Label(pf, text="Имена параметров для «Обозначение» (через запятую, по порядку поиска):").pack(anchor="w")
        e_des = ttk.Entry(pf, width=92)
        e_des.insert(0, ", ".join(settings.get("param_designation", DEFAULT_SETTINGS["param_designation"])))
        e_des.pack(fill="x", pady=(0, 6))
        ttk.Label(pf, text="Имена параметров для «Наименование»:").pack(anchor="w")
        e_nam = ttk.Entry(pf, width=92)
        e_nam.insert(0, ", ".join(settings.get("param_name", DEFAULT_SETTINGS["param_name"])))
        e_nam.pack(fill="x", pady=(0, 6))
        ttk.Label(pf, text="Имена параметров для «Материал»:").pack(anchor="w")
        e_mat = ttk.Entry(pf, width=92)
        e_mat.insert(0, ", ".join(settings.get("param_material", DEFAULT_SETTINGS["param_material"])))
        e_mat.pack(fill="x")
        ttk.Label(win, text="Список проверяется по порядку — берётся первое НЕПУСТОЕ.\n"
                            "Разделитель правил — ЗАПЯТАЯ. Правило = имя параметра ИЛИ шаблон:\n"
                            "  {NAME_1} {NAME_2}      → склеит в одну строку: M5x20 ГОСТ 11738-72\n"
                            "  {ИМЯ} — значение; \"текст\" — вставить текст (кавычки НЕ выводятся);\n"
                            "  + — склейка без пробела; обычный пробел = пробел; пустые части отбрасываются.\n"
                            "Пример:  NAME_1, NAME_2, НАИМЕНОВАНИЕ    или    {NAME_1} {NAME_2}, НАИМЕНОВАНИЕ",
                  justify="left").pack(anchor="w", padx=8, pady=(0, 8))

        def apply():
            cols[:] = ["Файл"] + [f for f in ALL_FIELDS if f != "Файл" and vars_[f].get()]
            settings["columns"] = list(cols)
            settings["param_designation"] = split_list(e_des.get())
            settings["param_name"] = split_list(e_nam.get())
            settings["param_material"] = split_list(e_mat.get())
            save_settings()
            rebuild_tree()
            lbl.config(text="столбцы сохранены")
            win.destroy()

        ttk.Button(win, text="Применить и сохранить", command=apply).pack(anchor="w", padx=8, pady=(0, 10))

    def hist_settings():
        return {"max_size_mb": float(e_max.get() or 0), "recurse": var_rec.get()}

    def show_history():
        items = tree.selection()
        if not items:
            messagebox.showinfo(APP_TITLE, "Выберите строку в таблице.")
            return
        row = _ROWS.get(items[0]) or {}
        path = row.get("_path")
        if not path:
            return
        history_window(root, tk, ttk, filedialog,
                       "История изменений — %s" % os.path.basename(path),
                       lambda: history_rows_copy_aware(path, hist_settings()),
                       settings=settings, save_settings=save_settings,
                       status=os.path.basename(path))

    def show_folder_history():
        folder = e_folder.get().strip()
        if not os.path.isdir(folder):
            messagebox.showwarning(APP_TITLE, "Сначала выберите папку.")
            return
        history_window(root, tk, ttk, filedialog,
                       "История изменений — %s" % folder,
                       lambda: history_folder(folder, hist_settings()),
                       settings=settings, save_settings=save_settings,
                       status=folder)

    q = queue.Queue()

    def poll_scan():
        try:
            while True:
                msg = q.get_nowait()
                if msg[0] == "row":
                    r = msg[1]
                    rows_all.append(r)
                    pat = e_filter.get().strip()
                    if match_filter(r, cols, pat):
                        tree.insert("", "end", iid=row_uid(r), values=[_show_val(r, c) for c in cols])
                elif msg[0] == "walk":
                    _secs = time.time() - getattr(root, "_plm_t0", time.time())
                    # V107: индикатор — обход склада (процент неизвестен → крутилка)
                    work_start("ищу файлы на складе…")
                    lbl.config(text="ищу файлы: найдено %d%s (%.0f с)"
                               % (msg[1], " — обход готов, читаю изменённое…" if msg[2] else "", _secs))
                elif msg[0] == "prog":
                    _secs = time.time() - getattr(root, "_plm_t0", time.time())
                    # V107: индикатор с процентом чтения файлов
                    work_progress(msg[1], msg[2])
                    lbl.config(text="%d / %d · прочитано %d, пропущено (без изменений) %d · %.0f с · %s"
                               % (msg[1], msg[2], msg[4], msg[5], _secs, msg[3][:40]))
                else:
                    st = msg[2] if len(msg) > 2 else {}
                    _secs = time.time() - getattr(root, "_plm_t0", time.time())
                    if st.get("busy"):
                        lbl.config(text="Занято: %s" % st["error"])
                    elif st.get("error"):
                        lbl.config(text="скан не удался: %s" % st["error"])
                    else:
                        roots_now = [r for r in roots_of(e_folder.get(), e_folder2.get())
                                     if os.path.isdir(r)]
                        rows = db_rows(roots_now or None, int(settings.get("show_limit") or 50000))
                        total = db_total(roots_now or None)
                        rows_all.clear()
                        tree.delete(*tree.get_children())
                        rows_all.extend(rows)
                        redraw()
                        # 🔴 28.10.2026: «ОШИБОК ЧТЕНИЯ» — ОБЯЗАТЕЛЬНАЯ часть итога. Без неё
                        # поломка разбора выглядит как успех (`new=0`), и владелец говорит
                        # «сканер не работает», а причины не видно (живой случай: NameError на 2728 файлах).
                        _ne = int(st.get("errors") or 0)
                        lbl.config(text="скан базы за %.1f с: новых %d · изменённых %d · "
                                        "пропущено (без изменений) %d · в базе %d, показано %d · исключено папок %d · "
                                        "убрано строк %d%s%s"
                                   % (_secs, st.get("new", 0), st.get("mod", 0), st.get("skipped", 0),
                                      total, len(rows), len(exclude_list(settings.get("exclude"))),
                                      st.get("excluded", 0),
                                      ("; НЕ ПРОЧИТАНО %d ФАЙЛОВ — см. лог" % _ne) if _ne else "",
                                      "; ОСТАНОВЛЕНО" if st.get("stopped") else ""))
                        # 🔴 30.10.2026: запомнить итог — `work_stop()` ниже НЕ должен его затирать.
                        _busy["last"] = lbl.cget("text")
                        log_line("scan: %s -> новых %d, изменённых %d, пропущено %d за %.1f с"
                                 % (" + ".join(roots_now) or "вся база", st.get("new", 0),
                                    st.get("mod", 0), st.get("skipped", 0), _secs))
                    # 🔴 28.10.2026 (владелец: «жмёшь на сканер — он пишет "готов" при любых режимах»):
                    # `work_stop()` БЕЗУСЛОВНО перетирал текст — и честное «скан не удался: …» (выше),
                    # и «Занято: …» превращались в «готов». Отсюда вывод «сканер не работает»: скан
                    # падал на КАЖДОМ файле (`new=0, mod=0`), а окно бодро писало «готов».
                    # Теперь: при ошибке/занятости — НЕ трогаем текст, показываем причину.
                    if st.get("busy") or st.get("error"):
                        work_stop("")               # индикатор выключить, текст НЕ затирать
                    else:
                        work_stop()
                        _run_auto_maintain()        # V214: тихое автообслуживание БД после скана
                        # 🔴 V216: журнал изменился — кэш «Реки» устарел. Если вкладка открыта,
                        # перерисовать сразу (раньше «Река» показывала старые данные до «Обновить»).
                        try:
                            _last.pop("rv_sig", None)
                            if nb.select() == str(tab_river):
                                _river_show(True)
                        except Exception:
                            pass
                    root._plm_scan_active = False
                    try:
                        root._plm_db_stamp = _active_stamp()
                    except Exception:
                        pass
                    btn.config(state="normal")
                    b_refull.config(state="normal")
                    b_stop.config(state="disabled")
                    return
        except queue.Empty:
            pass
        root.after(120, poll_scan)

    def worker(roots, opts):
        import engine as eng
        res = {}

        def pc(n, total, read_n=0, skip_n=0):
            # 🔴🔴 V160: РАНЬШЕ здесь было `q.put(("prog", n, total, "", 0, 0))` — «прочитано»
            # и «пропущено» ВСЕГДА 0, и владелец видел «50300 / 60167 · прочитано 0 ·
            # пропущено 0 · 846 с» (скан шёл, а числа врали). Теперь передаём РЕАЛЬНЫЕ
            # `new+mod` (прочитано) и `skipped` (пропущено по кэшу) из сканера.
            q.put(("prog", n, total, "", read_n, skip_n))

        def wc(n_found, dp):
            # 🔴 30.10.2026: прогресс ОБХОДА склада (до чтения файлов). Без него окно висело
            # «ищу файлы…» молча всё время обхода (70 000 файлов). Сигнал "walk" уже принимается
            # в poll_scan (показывает «ищу файлы: найдено N (сек)»).
            q.put(("walk", n_found, False, dp))

        try:
            # 🔴 `remember=True` — ТОЛЬКО окно имеет право записывать корни скана в базу
            # (`meta.roots`). Пробы/CLI зовут `scan_to_base` без этого флага и корни не портят.
            res = eng.scan_to_base(roots, float(opts.get("max_size_mb", 24)), 3600.0,   # V86: «or 8» убивал 0
                                   (int(e_depth.get() or 0) or None),
                                   progress_cb=pc,
                                   walk_cb=wc,
                                   stop_cb=lambda: getattr(root, "_plm_stop", False),
                                   full=bool(opts.get("full")),
                                   recurse=bool(opts.get("recurse", True)),
                                   latest_only=bool(opts.get("latest_only", True)),
                                   remember=True,
                                   param_cfg={"pdes": settings.get("param_designation"),
                                              "pname": settings.get("param_name"),
                                              "pmat": settings.get("param_material")},
                                   exclude=exclude_list(settings.get("exclude"))) or {}
        except Exception as e:
            res = {"error": str(e)}
        q.put(("done", 0, res))

    def go(full=None):
        """ЗАПУСТИТЬ СКАН. `full=None` (кнопка «Сканировать») — обычный режим: читаем только
        изменённое (кэш `размер+время`). `full=True` (кнопка «Перечитать всё») — РАЗОВЫЙ полный
        пересчёт. В настройки режим НЕ пишется: настройка есть, но кнопки её не меняют.

        🔴 V161 (владелец: «кнопка должна только запускать скан, а как читать/перечитывать —
        это настройки, не кнопка»): раньше режим брался из галочки `var_full.get()`; её забывали
        снять — и КАЖДЫЙ скан шёл полным (кэш не работал, база росла).
        """
        folder = norm_path(e_folder.get())
        if not os.path.isdir(folder):
            messagebox.showwarning(APP_TITLE, "Выберите папку.")
            return
        folder2 = norm_path(e_folder2.get()) if e_folder2.get().strip() else ""
        roots = [r for r in scan_roots(folder, folder2, settings.get("folders")) if os.path.isdir(r)]
        if folder2 and not os.path.isdir(folder2):
            messagebox.showwarning(APP_TITLE, "Папка2 не найдена — скан её пропустит,\n"
                                              "но путь я сохраню:\n%s" % folder2)
        # список путей держим согласным с полями: первые две — Папка1 и Папка2, дальше — из «Путей…»
        rest = [x for x in (settings.get("folders") or [])
                if norm_path(x) not in (folder, folder2)]
        settings["folders"] = ([folder] if folder else []) + ([folder2] if folder2 else []) + rest
        try:
            show_paths()
        except Exception:
            pass
        e_folder.delete(0, "end")
        e_folder.insert(0, folder)
        tree.delete(*tree.get_children())
        rows_all.clear()
        # 🔴 V161: РЕЖИМ — ИЗ АРГУМЕНТА КНОПКИ, НЕ ИЗ ГАЛОЧКИ. «Сканировать» → full=False (кэш
        # работает). «Перечитать всё» → full=True, но ТОЛЬКО ЭТОТ прогон: `var_full` в настройки
        # НЕ пишется, поэтому следующий обычный скан снова читает лишь изменённое.
        _full = bool(full) if full is not None else bool(settings.get("full", False))
        opts = {"max_size_mb": float(e_max.get() or 0), "recurse": var_rec.get(),
                "latest_only": var_lat.get(), "full": _full}
        lbl.config(text=("ПОЛНЫЙ скан (перечитать всё)…" if _full else "скан изменённого…"))
        btn.config(state="disabled")
        b_refull.config(state="disabled")
        b_stop.config(state="normal")
        root._plm_stop = False
        root._plm_scan_active = True          # пока скан идёт — автообновление не мешает
        root._plm_t0 = time.time()
        _hint = ""
        try:
            import engine as _e
            _roots = json.loads(_e.meta_get("roots") or "null") or []
            if _roots and not any(folder.lower().startswith(r.rstrip("\\").lower()) for r in _roots):
                _hint = "  (папка ВНЕ базы: %s — будет прочитано заново)" % "; ".join(_roots)
        except Exception:
            pass
        lbl.config(text="ищу файлы…" + _hint)
        # 🔴 V161: `"full"` в настройки НЕ пишем. Иначе режим «залипал»: один раз включённый
        # полный скан оставался в settings.json, и КАЖДЫЙ следующий запуск программы читал
        # его как «перечитать всё» (кэш мёртв, база растёт). Режим теперь живёт ТОЛЬКО
        # в аргументе кнопки — «залипнуть» ему негде.
        settings.update({"max_size_mb": opts["max_size_mb"],
                         "recurse": opts["recurse"], "latest_only": opts["latest_only"],
                         "depth": int(e_depth.get() or 0), "purge_keep": int(e_keep.get() or 2),
                         "auto_refresh": var_auto.get(),
                         "show_limit": max(1000, min(1000000, int(sp_limit.get() or 50000)))})
        settings.pop("full", None)          # убрать старое «залипшее» значение из настроек
        save_settings()
        threading.Thread(target=worker, args=(roots, opts), daemon=True).start()
        root.after(120, poll_scan)

    def export():
        if not rows_all:
            return
        p = filedialog.asksaveasfilename(defaultextension=".csv", initialfile="plm_items.csv",
                                         filetypes=[("CSV", "*.csv")])
        if p:
            save_csv(shown or rows_all, p)
            lbl.config(text="выгружено: %s" % os.path.basename(p))

    def _bom_rows(model, depth=25):
        """V83: рекурсивный состав изделия для CSV: [(уровень, модель, обозначение, наименование,
        материал, кол-во, объём, rev, роль)]. Кол-во — на родительскую позицию; повторы сохраняются."""
        down = eng.plm_down_data(model, depth)
        plan, order, cap = [(model, 1, 0)], [], 50000
        qi = 0
        while qi < len(plan):
            m, q, lvl = plan[qi]
            qi += 1
            order.append((m, q, lvl))
            if len(order) >= cap:
                break
            for ch, cq in down.get(m, []) or []:
                plan.append((ch, cq, lvl + 1))
        info = {}
        mods = [m for m, _, _ in order]
        for s in range(0, len(mods), 500):     # пачками — лимит параметров SQLite
            info.update(eng.models_info(mods[s:s + 500]))
        rows = []
        for m, q, lvl in order:
            i8 = info.get(m, ("", "", "", 0, "", "", 0, 0))
            rows.append((lvl, m, i8[0], i8[1], i8[2], q,
                         ("%.0f" % i8[3]) if i8[3] else "", i8[4], i8[5]))
        return rows

    def export_bom():
        """V83: состав текущего изделия нижнего окна -> CSV (utf-8-sig + «;», как save_csv)."""
        import csv
        m = _last.get("model") or _last.get("pick") or ""
        if not m:
            lbl.config(text="выбери изделие — от чего строить состав CSV")
            return
        p = filedialog.asksaveasfilename(defaultextension=".csv",
                                         initialfile="%s_состав.csv" % m,
                                         filetypes=[("CSV", "*.csv")])
        if not p:
            return
        try:
            rows = _bom_rows(m)
            with open(p, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["Уровень", "Модель", "Обозначение", "Наименование",
                            "Материал", "Кол-во", "Объём,мм³", "Rev", "Роль"])
                w.writerows(rows)
            lbl.config(text="выгружено: %s (позиций %d)" % (os.path.basename(p), len(rows)))
        except Exception as e:
            lbl.config(text="CSV не выгружен: %s" % e)

    # --- КОПИРОВАТЬ / ВСТАВИТЬ: Ctrl+C/V/X/A и ПКМ во всех полях и таблицах ---
    # ГРАБЛЯ (V35): НЕЛЬЗЯ вешать bind_all на Ctrl+V и тут же делать event_generate("<<Paste>>") —
    # у полей (Entry/TEntry/Text/Spinbox/Combobox) СВОЙ class-binding на <<Paste>>, а он срабатывает
    # РАНЬШЕ тега "all" (порядок bindtags: виджет → класс → родитель → all). Итог: нативная вставка
    # + наша = ДВЕ вставки подряд (жалоба владельца 02.10.2026, окно «Столбцы и параметры»).
    # Поэтому: если класс виджета умеет событие сам — молча возвращаем "break" и НЕ генерируем.
    _NATIVE = {}

    def _has_native(w, seq):
        """Есть ли у класса виджета собственная обработка виртуального события."""
        try:
            cls = w.winfo_class()
        except Exception:
            return False
        key = (cls, seq)
        if key in _NATIVE:
            return _NATIVE[key]
        ok = False
        try:
            ok = bool(w.tk.call("bind", cls, seq))
        except Exception:
            ok = False
        _NATIVE[key] = ok
        return ok

    def _foc():
        try:
            return root.focus_get()
        except Exception:
            return None

    def _clip_ev(seq, ev=None):
        w = _foc()
        try:
            if w is not None and not _has_native(w, seq):
                w.event_generate(seq)
        except Exception:
            pass
        return "break"

    def _on_copy(ev=None):
        """Копировать ПРЯМО (родной <<Copy>> в русской раскладке не срабатывает)."""
        w = _foc()
        try:
            if isinstance(w, ttk.Treeview):
                txt = "\n".join("\t".join(str(x) for x in w.item(i, "values")) for i in w.selection())
            elif isinstance(w, tk.Text):
                txt = w.get("sel.first", "sel.last")
            elif isinstance(w, (tk.Entry, ttk.Entry)):
                txt = w.selection_get()
            else:
                txt = ""
            if txt:
                root.clipboard_clear()
                root.clipboard_append(txt)
        except Exception:
            pass
        return "break"

    def _on_paste(ev=None):
        """Вставить ПРЯМО из буфера (родной <<Paste>> в русской раскладке не срабатывает)."""
        w = _foc()
        try:
            txt = root.clipboard_get()
        except Exception:
            return "break"
        try:
            if isinstance(w, tk.Text):
                w.insert("insert", txt)
            elif isinstance(w, (tk.Entry, ttk.Entry)):
                w.insert(w.index("insert"), txt)
        except Exception:
            pass
        return "break"

    def _on_cut(ev=None):
        w = _foc()
        _on_copy()
        try:
            if isinstance(w, tk.Text):
                w.delete("sel.first", "sel.last")
            elif isinstance(w, (tk.Entry, ttk.Entry)):
                w.delete("sel.first", "sel.last")
        except Exception:
            pass
        return "break"

    def _sel_all(ev=None):
        w = _foc()
        try:
            if isinstance(w, tk.Text):
                w.tag_add("sel", "1.0", "end-1c")
            elif isinstance(w, (tk.Entry, ttk.Entry)):
                w.selection_range(0, "end")
                w.icursor("end")
            elif isinstance(w, ttk.Treeview):
                w.selection_set(w.get_children())
        except Exception:
            pass
        return "break"

    def _menu_pop(ev):
        w = ev.widget
        try:
            w.focus_set()                      # действия — по ЭТОМУ виджету
        except Exception:
            pass
        m = tk.Menu(root, tearoff=0)
        try:
            m.add_command(label="Копировать", command=_on_copy)
            if not isinstance(w, ttk.Treeview):
                m.add_command(label="Вырезать", command=_on_cut)
                m.add_command(label="Вставить", command=_on_paste)
            m.add_separator()
            m.add_command(label="Выделить всё", command=_sel_all)
            m.tk_popup(ev.x_root, ev.y_root)
        finally:
            m.grab_release()

    def _bind_clip(w):
        try:
            w.bind("<Button-3>", _menu_pop, add="+")
        except Exception:
            pass

    def _bind_clip_all():
        def walk(w):
            for ch in w.winfo_children():
                try:
                    if isinstance(ch, (tk.Entry, ttk.Entry, tk.Text, ttk.Treeview)):
                        _bind_clip(ch)
                except Exception:
                    pass
                walk(ch)
        try:
            walk(root)
        except Exception:
            pass

    # Ctrl+C/V/X/A в ЛЮБОЙ раскладке. В кириллице keysym другой, поэтому <Control-c>
    # не срабатывает; ориентируемся на ФИЗИЧЕСКУЮ клавишу (keycode=VK: C=67, V=86, X=88, A=65)
    # плюс запасной вариант по keysym (латиница и кириллица).
    def _clip_ctrl(ev):
        # ЛАТИНСКАЯ раскладка: у полей (Entry/TEntry/Text/Spinbox/Combobox) ЕСТЬ нативный
        # `<<Copy/Paste/Cut/SelectAll>>` (проверено `bind <класс> <<Paste>>`), и он срабатывает
        # РАНЬШЕ тега "all" (порядок виджет→класс→родитель→all). Поэтому НЕ дублируем: отдаём полю.
        # Нет нативного (Treeview) — делаем сами. КИРИЛЛИЦА/прочая раскладка: нативного нет вовсе →
        # делаем сами по ФИЗИЧЕСКОЙ клавише (keycode: C=67, V=86, X=88, A=65 — не зависит от раскладки).
        w = _foc()
        kc = getattr(ev, "keycode", None)
        ks = (getattr(ev, "keysym", "") or "").lower()
        latin = {"c": ("<<Copy>>", _on_copy), "v": ("<<Paste>>", _on_paste),
                 "x": ("<<Cut>>", _on_cut), "a": ("<<SelectAll>>", _sel_all)}
        if ks in latin:
            seq, fn = latin[ks]
            if w is not None and _has_native(w, seq):
                return "break"            # поле обработает само — ДВОЙНОЙ вставки не будет
            return fn(ev)
        if kc == 67:
            return _on_copy(ev)
        if kc == 86:
            return _on_paste(ev)
        if kc == 88:
            return _on_cut(ev)
        if kc == 65:
            return _sel_all(ev)

    # 07.10.2026: буквенные Ctrl-привязки УБРАНЫ — их дублировал общий `_clip_ctrl` (плюс нативный
    # класс-бантинг полей) → ДВОЙНАЯ вставка Ctrl+V. Остаются только Insert-варианты (их `_clip_ctrl`
    # не трогает — другой keycode) + единый разбор `_clip_ctrl` ниже.
    for _seq, _fn in (
        ("<Control-Insert>", _on_copy), ("<Shift-Insert>", _on_paste),
    ):
        try:
            root.bind_all(_seq, _fn)
        except Exception:
            pass
    root.bind_all("<Control-KeyPress>", _clip_ctrl, add="+")
    root.after(700, _bind_clip_all)                 # ПКМ-меню в существующих полях

    def _offer_archive_cleanup():
        """САМОПЕРЕСТРОЙКА: если в базе остался тяжёлый архивный сырой импорт — предложить убрать.
        Размеры/история (arch_dims/arch_dim_ch) и текущее состояние НЕ трогаем."""
        try:
            info = eng.cleanup_archive_tables(do=False)
        except Exception:
            return
        n = info.get("rows") or 0
        if not n:
            return

        def ask():
            rus = lambda x: "{:,}".format(int(x)).replace(",", " ")
            if messagebox.askyesno(
                    "Уборка архива",
                    "В базе %s лишних архивных строк (сырой импорт срезов).\n\n"
                    "Убрать? База уменьшится в разы. Размеры/история и ТЕКУЩЕЕ состояние "
                    "изделий останутся." % rus(n)):
                def work():
                    res = eng.cleanup_archive_tables(do=True)
                    tail = ("\n(сжатие файла не прошло: %s)" % res.get("vacuum_error")
                            ) if res.get("vacuum_error") else ""
                    root.after(0, lambda: messagebox.showinfo(
                        "Уборка архива",
                        "Убрано таблиц: %d, строк: %s.%s"
                        % (len(res.get("dropped", [])), rus(res.get("rows", 0)), tail)))
                threading.Thread(target=work, daemon=True).start()

        try:
            root.after(0, ask)
        except Exception:
            pass

    root.after(1200, _offer_archive_cleanup)

    btn.config(command=go)

    # V103 (24.10.2026) ЛЕНИВАЯ ЗАГРУЗКА: окно ПОКАЗЫВАЕТСЯ СРАЗУ, данные догружаются после.
    # Раньше db_summary+load_base+check_base шли ДО mainloop — окно «не появлялось», пока
    # не обойдётся весь диск Z: (1.5–2.3 с). Теперь: сперва пустое окно → сводка базы →
    # первая порция списка → проверка актуальности в ФОНЕ → добор остатка.
    def _startup_load():
        _bs = db_summary()
        log_line("base: изделий %d, файлов с копиями версий %d, связей %d, папок %d, изменений %d"
                 % (_bs.get("models", 0), _bs.get("files", 0), _bs.get("links", 0),
                    _bs.get("folders", 0), _bs.get("changes", 0)))
        if not _bs.get("files"):
            lbl.config(text="база пуста — нажмите «Сканировать»")
            return
        # V35: цифры по-человечески — главная = ИЗДЕЛИЯ (без дублей .1/.2), рядом файлы с копиями версий
        # 07.10.2026: если правила разбора новее базы — ПРЯМО ГОВОРИМ, что нужен полный скан
        _tag_note = "   ⚠ ПРАВИЛА РАЗБОРА ИЗМЕНИЛИСЬ — нужен СКАН (перечитает все файлы)"
        try:
            _tag_note = _tag_note if eng.parser_tag_changed() else ""
        except Exception:
            _tag_note = ""
        lbl.config(text="база: изделий %d (файлов с копиями версий %d) · изменений %d — читаю из базы…%s"
                   % (_bs.get("models", 0), _bs.get("files", 0), _bs.get("changes", 0), _tag_note))
        load_base(first=True)              # ПЕРВАЯ ПОРЦИЯ — сразу, остальное доберётся фоном
        root._plm_db_stamp = _active_stamp()
        root.after(50, check_base)         # проверка диска — в ФОНЕ (не держит окно)
        root.after(400, live_auto)         # нижнее дерево ПЛМ строится само при открытии

    def _ask_full_scan():
        """🔴 V137: ОПОВЕЩЕНИЕ «НУЖЕН ПОЛНЫЙ СКАН» (просьба владельца 28.10.2026).

        Владелец: «Нужно придумать оповещение, когда нужен полный скан базы (вот допустим
        после обновления чтобы наполнить ее полностью!)».

        Когда срабатывает: правила разбора в базе СТАРШЕ кода (`PARSER_TAG` сменился) — значит
        в базе НЕ ХВАТАЕТ связей, которые новый парсер умеет читать (напр. V137: кириллица
        в наследовании, все записи MERGE_BASE_PART). База работает, но НЕПОЛНАЯ.
        Спрашиваем прямо и предлагаем запустить ПОЛНЫЙ скан одной кнопкой.
        """
        try:
            if not eng.parser_tag_changed():
                return
        except Exception:                       # noqa: BLE001
            return
        note = ("ПРАВИЛА РАЗБОРА ОБНОВИЛИСЬ.\n\n"
                "База собрана СТАРЫМ кодом — в ней НЕ ХВАТАЕТ связей, которые новый умеет "
                "читать (улучшен разбор наследования, кодировок, зеркал).\n\n"
                "Запустить ПОЛНЫЙ скан (перечитает все файлы и наполнит базу целиком)?\n"
                "Это займёт время, зато база станет полной.")
        try:
            if messagebox.askyesno("PLM Reader — нужен ПОЛНЫЙ СКАН", note):
                # 🔴 V161: зовём `go(full=True)` — РАЗОВЫЙ полный скан. В настройки НЕ пишем
                # (раньше `settings["full"]=True` «залипал» навсегда и убивал кэш).
                go(full=True)
        except Exception as ex:                  # noqa: BLE001
            log_line("full-scan prompt: %s" % ex)

    root.after(1400, _ask_full_scan)            # после отрисовки окна, не мешая старту

    root.after(15000, watch_db)            # автообновление: если базу обновил другой ПК

    # 07.10.2026 (V54): НАСТРОЙКИ — СЛЕВА (узкая прокручиваемая колонка), статус — ВНИЗУ,
    # основное поле — ПОПОЛАМ справа (верх: список изделий, низ: детали)
    try:
        for _w in (top, data, vpan, lhost):
            _w.pack_forget()
        data.pack(side="bottom", fill="x", padx=6, pady=(0, 6))    # самый низ — строка состояния
        lhost.pack(side="left", fill="y", padx=(6, 0), pady=6)     # слева — настройки и кнопки
        vpan.pack(side="left", fill="both", expand=True, padx=6, pady=(0, 6))   # справа — два окна
    except Exception:
        pass

    try:                                   # окно не «прыгает» при переключении вкладок
        root.update_idletasks()
        # V106: окно ВЫШЕ и не шире экрана — иначе полоса задач («ПУСК») перекрывала низ,
        # где строка состояния/лог, и окно приходилось каждый раз перетаскивать.
        _sw, _sh = root.winfo_screenwidth(), root.winfo_screenheight()
        _w = min(1520, max(1000, _sw - 40))
        _h = min(900, max(600, _sh - 120))     # запас снизу под панель задач
        _x = max(0, (_sw - _w) // 2)
        _y = 0 if _sh - _h < 140 else max(0, (_sh - _h) // 2 - 40)   # чуть выше центра
        root.geometry("%dx%d+%d+%d" % (_w, _h, _x, _y))
        _half_try()                        # разделитель — в половину (с повторами, пока не разложится)
    except Exception:
        pass
    try:                                   # тихая проверка обновлений при старте (есть — предложит)
        root.after(2500, lambda: check_updates_ui(False))
    except Exception:
        pass
    # ==== 28.11.2026 (V221): API-поток — управление PLM без вспомогательных скриптов.
    # Единственный исполнитель — этот процесс окна; команды из api\in, ответы в api\out.
    try:
        import plm_api_adapter as _api_mod
        _API_GLOBAL.server = _api_mod.build_api()
        _API_GLOBAL.server.start()
        _API_GLOBAL.ui_refresh = _api_refresh_log    # вкладка «API» обновляет свой журнал
        root.after(5000, lambda: _api_ui_tick(root))
    except Exception as _e:                        # API не должен ронять окно
        try:
            log_line("API: не поднялся (%s)" % _e)
        except Exception:
            pass
    root.mainloop()
