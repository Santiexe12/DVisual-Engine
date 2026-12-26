"""Controles disponibles antes de iniciar el juego. Medidas en el lienzo 1280 × 720."""
ROULETTE_PREFIX = "ruleta.enfoque."
ROULETTE_PARTS = [
    ("backdrop", "GIF de fondo", (0, 0, 1280, 720), -10),
    ("wheel", "Rueda y sus adornos", (554, 73, 172, 188), 0),
    ("title", "Nombre del resultado", (340, 290, 600, 40), 5),
    ("text", "Explicación del resultado", (340, 332, 600, 28), 5),
    ("disk", "Disco de las casillas", (554, 89, 172, 172), 1),
    ("frame", "Marco animado", (543, 78, 194, 194), 2),
    ("hub", "Centro", (624, 159, 32, 32), 3),
    ("pointer", "Flecha", (626, 71, 28, 28), 4),
    ("left", "Adorno izquierdo", (455, 134, 82, 82), 2),
    ("right", "Adorno derecho", (743, 134, 82, 82), 2),
    ("spin", "Aviso mientras gira", (612, 249, 56, 56), 2),
    ("result", "Insignia del resultado", (612, 249, 56, 56), 2),
]
ROULETTE_LAYERS = {ROULETTE_PREFIX + key: layer for key, _, _, layer in ROULETTE_PARTS}
GROUPS = {
    "roulette_focus": ("Ruleta · acercamiento", [
        (ROULETTE_PREFIX + key, label, rect) for key, label, rect, _ in ROULETTE_PARTS
    ]),
    "stats": ("Barras y estadísticas", [
        ("hud._health_fill^", "Barra de vida", (140, 54, 250, 16)),
        ("hud._health_value", "Vida · número", (50, 25, 74, 50)),
        ("hud._health_walker", "Vida · personaje", (24, 23, 42, 56)),
        ("hud._shield_track", "Barra de escudo", (140, 46, 250, 6)),
        ("hud._zombies_value^", "Enemigos vivos", (1030, 24, 92, 54)),
        ("hud._kills_value^", "Bajas", (1150, 24, 90, 54)),
        ("survival._points_label", "Puntos", (490, 66, 130, 24)),
        ("survival._level_label", "Ola o nivel", (640, 66, 150, 24)),
        ("survival._bar_fill^", "Progreso de nivel", (490, 92, 300, 5)),
        ("survival._combo_mult", "Multiplicador de combo", (595, 108, 90, 50)),
        ("survival._combo_bar^", "Tiempo del combo", (560, 161, 160, 4)),
        ("waves._boss_bar", "Vida del jefe de ola", (450, 96, 380, 10)),
        ("final_stretch._boss_ui", "Jefe del tramo final", (450, 86, 380, 44)),
        ("hud._ammo_mag", "Balas en el cargador", (1070, 620, 86, 60)),
        ("hud._ammo_reserve", "Munición de reserva", (1170, 640, 77, 30)),
        ("hud._ammo_name", "Nombre del arma", (1050, 682, 196, 22)),
    ]),
    "events": ("Eventos y avisos", [
        ("ruleta._root", "Ruleta completa · rueda y textos", (340, 73, 600, 287)),
        ("ruleta._wheel", "Ruleta · rueda y flecha", (554, 73, 172, 188)),
        ("ruleta._title", "Ruleta · resultado", (340, 290, 600, 40)),
        ("ruleta._text", "Ruleta · explicación", (340, 332, 600, 28)),
        ("survival._banner", "Anuncio de ronda o evento", (0, 170, 1280, 100)),
        ("survival._round_art", "Cartel animado de ronda", (340, 170, 600, 78)),
        ("survival._event_label", "Evento · nombre", (510, 22, 260, 20)),
        ("survival._event_fill^", "Evento · tiempo restante", (510, 45, 260, 4)),
        ("meta._multi_label", "Anuncio de bajas múltiples", (420, 260, 440, 56)),
        ("meta._toast_box", "Aviso de logro", (820, 95, 420, 74)),
        ("hud._ammo_hint", "Aviso de recarga", (1025, 594, 220, 26)),
        ("hud._altar_text", "Texto del objetivo", (380, 54, 520, 26)),
        ("combat_feedback._death_label", "Anuncio de muerte", (340, 286, 600, 72)),
        ("coop_session._respawn_panel", "Reaparición en cooperativo", (390, 270, 500, 125)),
        ("coop_session._score_label", "Marcador cooperativo", (500, 20, 280, 50)),
    ]),
    "controls": ("Inventario y controles", [
        ("hud._crosshair", "Mira de apuntado", (600, 320, 80, 80)),
        ("hotbar._panels[0]^", "Barra rápida completa", (328, 636, 624, 64)),
        ("hotbar._name_label", "Nombre del objeto elegido", (440, 600, 400, 30)),
        *[(f"hotbar._panels[{i}]", f"Inventario · ranura {i+1}", (328+70*i,636,64,64)) for i in range(9)],
        *[(f"touch.{key}", label, box) for key,label,box in [
            ("move","Stick de movimiento",(60,500,160,160)), ("aim","Stick de apuntado",(870,136,160,160)),
            ("fire","Táctil · disparar",(1030,455,160,160)), ("jump","Táctil · saltar",(878,563,104,104)),
            ("melee","Táctil · golpe",(1062,322,96,96)), ("use","Táctil · usar",(886,411,88,88)),
            ("pause","Táctil · pausa",(1194,120,60,60))]],
    ]),
}
