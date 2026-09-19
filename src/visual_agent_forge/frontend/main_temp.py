from nicegui import ui


@ui.page('/')
def main_dashboard():
    ui.colors(primary='#0284c7')

    # Status/State für die aktive Navigation
    active_tab = {'name': 'workbench'}

    # 1. SIDEBAR
    with ui.left_drawer(value=True).classes(
            'bg-slate-50 border-r border-slate-200 p-4 w-64 flex flex-col justify-between'):
        with ui.column().classes('w-full gap-1 items-stretch'):
            ui.image('/assets/img/vaf_logo.png').classes('w-full h-auto object-contain py-2 mb-2')

            # Helper für Navigations-Buttons
            def nav_btn(label: str, icon: str, tab_name: str):
                is_active = active_tab['name'] == tab_name
                bg_class = 'bg-sky-100 text-sky-700 font-bold' if is_active else 'hover:bg-slate-200/60 text-slate-700'

                return ui.button(
                    label,
                    icon=icon,
                    on_click=lambda: switch_tab(tab_name)
                ).props('flat align=left').classes(f'w-full rounded-lg {bg_class} tracking-wide text-xs')

            # Navigations-Menü
            nav_container = ui.column().classes('w-full gap-1')

            def render_navigation():
                nav_container.clear()
                with nav_container:
                    nav_btn('WORKBENCH', 'dashboard', 'workbench')
                    nav_btn('AGENTS', 'smart_toy', 'agents')
                    nav_btn('TASKS', 'assignment', 'tasks')
                    nav_btn('FLOWS', 'account_tree', 'flows')
                    nav_btn('SKILLS', 'tune', 'skills')
                    nav_btn('KNOWLEDGE', 'menu_book', 'knowledge')

            render_navigation()

        ui.label('v1.0.0').classes('text-xs text-slate-400 text-center w-full')

    # 2. DYNAMISCHER HAUPT-WORKSPACE
    content_area = ui.row().classes(
        'w-full h-[calc(100vh-2rem)] p-2 bg-slate-50 gap-2 items-stretch no-wrap justify-start')

    def switch_tab(tab_name: str):
        active_tab['name'] = tab_name
        render_navigation()  # UI der Navigation aktualisieren (Active State)
        render_content()  # Hauptinhalt austauschen

    def render_content():
        content_area.clear()

        # --- TAB: WORKBENCH (Chat + Inspector) ---
        if active_tab['name'] == 'workbench':
            with content_area:
                # Linke Spalte: Chat (55%)
                with ui.column().classes('w-[55%] h-full flex-none'):
                    chat = ChatUI(api_url="http://127.0.0.1:8000", agent_id="master_gui_agent",
                                  session_id="session-123")
                    chat.render()

                # Rechte Spalte: Inspector (45%)
                inspector_panel = ui.column().classes(
                    'w-[calc(45%-0.5rem)] h-full bg-white border border-slate-200 rounded-lg p-4 flex-none gap-3 items-stretch overflow-y-auto'
                )
                # ... Render Inspector Content ...

        # --- TAB: KNOWLEDGE (Kein Chat nötig, volle Breite) ---
        elif active_tab['name'] == 'knowledge':
            with content_area:
                with ui.column().classes(
                        'w-full h-full bg-white border border-slate-200 rounded-lg p-6 overflow-y-auto'):
                    ui.label('KNOWLEDGE BASE').classes('text-lg font-bold text-slate-800 mb-1')
                    ui.label('Verwalte hier Vektordatenbanken, Dokumenten-Embeddings und RAG-Quellen.').classes(
                        'text-xs text-slate-500 mb-6')

                    # Hier Komponenten für Upload, Chunking, Vektor-Suche etc. einfügen
                    with ui.row().classes('gap-4'):
                        ui.upload(on_upload=lambda e: ui.notify(f'Uploaded {e.name}')).classes('max-w-xs')

        # --- WEITERE TABS (Agents, Tasks, Flows, Skills) ---
        else:
            with content_area:
                with ui.column().classes('w-full h-full bg-white border border-slate-200 rounded-lg p-6'):
                    ui.label(f'{active_tab["name"].upper()} MANAGEMENT').classes('text-lg font-bold text-slate-800')
                    ui.label('Modul befindet sich im Aufbau.').classes('text-sm text-slate-400 mt-2')

    # Initialer Aufruf zum Laden der Workbench
    render_content()