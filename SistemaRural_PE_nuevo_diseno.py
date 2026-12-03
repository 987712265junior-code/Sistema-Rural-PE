"""SISTEMARURAL-PE: prototipo académico con persistencia SQLite local."""
import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import tkinter as tk
from datetime import datetime, timedelta
from functools import reduce
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk, filedialog
from xml.sax.saxutils import escape

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
PATRON_CODIGO = r'[PMCAFR][0-9]{4}'
FORMATO_FECHA = '%d/%m/%Y'
FORMATO_HORA = '%H:%M'
STOCK_MAXIMO = 100000

# Apariencia: para cambiar los colores basta con editar estas líneas.
FUENTE = 'Segoe UI'
COLOR_MENU = '#26332c'
COLOR_MENU_TEXTO = '#b9c6bd'
COLOR_PRIMARIO = '#3d6b4f'
COLOR_ACENTO = '#c98a2e'
COLOR_FONDO = '#f4f4f1'
COLOR_SUAVE_FONDO = '#e8eae5'
COLOR_BORDE = '#d3d7cf'
COLOR_TEXTO = '#222925'
COLOR_SUAVE = '#626d66'
COLOR_PELIGRO = '#a33b2c'
COLOR_IMAGEN = '#f7f7f7'  # Igual al fondo de la fotografía
ARCHIVO_BD = 'sistema_rural_demo_acceso_v2.db'

# Longitud máxima de cada campo (los que no aparecen admiten 12 caracteres).
LIMITES_CAMPOS = {
    'p_dni': 8, 'b_dni': 8, 'b_nombre': 60,
    'c_hora': 5, 'd_inicio': 5, 'd_fin': 5,
    'c_fecha': 10,
    'm_stock': 6, 'r_cantidad': 6,
    'p_nombre': 60, 'd_nombre': 60, 'd_especialidad': 60, 'a_tipo': 60,
    'm_nombre': 80,
    'a_diag': 500,
}
CAMPOS_NUMERICOS = {'p_dni', 'b_dni', 'm_stock', 'r_cantidad'}
CAMPOS_OCULTOS = {'b_dni'}  # El DNI solo se ve mientras se registra o actualiza

CLAVE = None  # Clave interna para proteger el DNI; se carga al abrir la base de datos.


# ---------------------------------------------------------------------------
# Validaciones
# ---------------------------------------------------------------------------
def nombre_valido(nombre):
    if not isinstance(nombre, str):
        return False

    if any(c in nombre for c in '\n\r\t'):
        return False

    limpio = nombre.strip()
    if not 3 <= len(limpio) <= 60:
        return False

    partes = re.split(r"\s+|['\-]", limpio)

    for parte in partes:
        if not parte or not parte.isalpha():
            return False

        palabra = parte.casefold()

        if re.search(r'(.)\1{2,}', palabra):
            return False

        if len(palabra) >= 3 and not any(c in 'aeiouyáéíóúü' for c in palabra):
            return False

        if palabra in {'asdf', 'asdfgh', 'qwerty', 'qwert', 'zxcv', 'zxcvbn', 'abcde', 'test', 'prueba'}:
            return False

    return True

def codigo_valido(codigo):
    if not isinstance(codigo, str):
        return False

    if not codigo:
        return False

    return re.fullmatch(PATRON_CODIGO, codigo) is not None

def validar_dni(dni):
    if not isinstance(dni, str):
        raise ValueError('El DNI debe ser una cadena de texto')
    if len(dni) != 8 or not dni.isascii() or not dni.isdigit():
        raise ValueError('El DNI debe tener exactamente 8 dígitos')
    if any(dni.count(n) > 2 for n in '0123456789'):
        raise ValueError('Ningún dígito puede repetirse más de dos veces')
    if dni in '0123456789' or dni in '9876543210':
        raise ValueError('No se permiten secuencias consecutivas completas')

def normalizar_hora(texto):
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}",texto): raise ValueError("Usa HH:MM")
    try:
        return datetime.strptime(texto, FORMATO_HORA).strftime(FORMATO_HORA)
    except ValueError:
        raise ValueError('Hora inválida: usa el formato HH:MM (ejemplo 08:30)') from None


def normalizar_fecha(texto):
    if not re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}",texto): raise ValueError("Usa DD/MM/AAAA")
    try:
        return datetime.strptime(texto, FORMATO_FECHA).strftime(FORMATO_FECHA)
    except ValueError:
        raise ValueError('Fecha inválida: usa el formato DD/MM/AAAA') from None


def huella(dni):
    """Devuelve el HMAC-SHA256 del DNI; el DNI completo nunca se guarda."""
    if CLAVE is None:
        raise ValueError('La base de datos no está abierta')
    return hmac.new(CLAVE, dni.encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# Modelo
# ---------------------------------------------------------------------------
# Datos básicos del paciente y validación del DNI.
class Paciente:
    def __init__(self, codigo, nombre, dni):
        validar_dni(dni)
        if not codigo_valido(codigo):
            raise ValueError('Código de paciente inválido')
        if not nombre_valido(nombre):
            raise ValueError('Nombre inválido: escribe un nombre coherente, sin números ni repeticiones')
        self._codigo, self._nombre = codigo, nombre
        self.set_dni(dni)
        self._historia = numero_Historia('H-' + codigo)  # Composición

    @classmethod
    def restaurar(cls, codigo, nombre, dni_hash, ultimos):
        """Reconstruye un paciente guardado, sin necesitar el DNI original."""
        paciente = cls.__new__(cls)
        paciente._codigo, paciente._nombre = codigo, nombre
        paciente.__dni, paciente._ultimos = dni_hash, ultimos
        paciente._historia = numero_Historia('H-' + codigo)
        return paciente

    def consultar_datos(self):
        return f'{self._codigo} | {self._nombre} | DNI: {self.get_dni()}'

    def actualizar_nombre(self, nombre):
        if not nombre_valido(nombre):
            raise ValueError('Nombre inválido: 3 a 60 caracteres, sin números ni repeticiones excesivas')
        self._nombre = nombre

    def coincide_dni(self, dni):
        return hmac.compare_digest(self.__dni, huella(dni))

    def get_codigo(self):
        return self._codigo

    def get_nombre(self):
        return self._nombre

    def get_dni(self):
        return '*****' + self._ultimos[-3:]

    def get_dni_protegido(self):
        """Datos del DNI que se almacenan: huella y últimos 4 dígitos."""
        return self.__dni, self._ultimos

    def get_historia(self):
        return self._historia

    def set_nombre(self, nombre):
        self.actualizar_nombre(nombre)

    def set_dni(self, dni):
        validar_dni(dni)
        self.__dni = huella(dni)
        self._ultimos = dni[-4:]


# Guarda las atenciones de cada paciente.
class numero_Historia:
    def __init__(self, numero):
        self._numero = numero
        self._atenciones = []

    def agregar_atencion(self, atencion):
        self._atenciones.append(atencion)

    def consultar_historia(self):
        return '\n'.join(a.mostrar_atencion() for a in self._atenciones) or 'Sin atenciones registradas'


# Clase base para el personal y sus turnos.
class PersonalSalud:
    def __init__(self, codigo, nombre, cargo):
        self._codigo, self._nombre, self._cargo = codigo, nombre, cargo
        self._turnos = []

    def asignar_turno(self, turno):
        if any(turno.se_superpone(t) for t in self._turnos):
            raise ValueError('Turno superpuesto')
        self._turnos.append(turno)  # Agregación

    def consultar_disponibilidad(self):
        return list(map(lambda t: t.mostrar_turno(), self._turnos))  # Programación funcional

    def atiende_a_las(self, hora):
        return any(t.incluye(hora) for t in self._turnos)


# Hereda los datos del personal de salud.
class Medico(PersonalSalud):
    def __init__(self, codigo, nombre, especialidad):
        super().__init__(codigo, nombre, 'Médico')  # Herencia
        self._especialidad = especialidad

    def diagnosticar(self, diagnostico):
        return diagnostico


# Horario de trabajo del médico.
class Turno:
    def __init__(self, inicio, fin):
        if inicio >= fin:
            raise ValueError('El fin debe ser posterior al inicio')
        self._inicio, self._fin = inicio, fin

    def incluye(self, hora):
        return self._inicio <= hora < self._fin

    def se_superpone(self, otro):
        return self._inicio < otro._fin and self._fin > otro._inicio

    def mostrar_turno(self):
        return f'{self._inicio} - {self._fin}'


# Relaciona al paciente, médico, fecha y hora.
class Cita:
    def __init__(self, codigo, paciente, medico, fecha, hora, estado='Programada'):
        self._codigo, self._paciente, self._medico = codigo, paciente, medico
        self._fecha, self._hora, self._estado = fecha, hora, estado

    def esta_programada(self):
        return self._estado == 'Programada'

    def mostrar_cita(self):
        return (f'{self._codigo} | {self._paciente.get_nombre()} | {self._medico._nombre} | '
                f'{self._fecha} {self._hora} | {self._estado}')

    def cancelar(self):
        if not self.esta_programada():
            raise ValueError('La cita no está programada')
        self._estado = 'Cancelada'

    def marcar_atendida(self):
        if not self.esta_programada():
            raise ValueError('La cita no está programada')
        self._estado = 'Atendida'


# Registra la atención y el diagnóstico.
class AtencionMedica:
    def __init__(self, codigo, cita, diagnostico, tipo):
        self._codigo, self._cita = codigo, cita
        self._diagnostico, self._tipo = diagnostico, tipo

    def mostrar_atencion(self):
        return f'{self._codigo} | {self._tipo} | Diagnóstico: {self._diagnostico}'


# Almacena el medicamento y sus existencias.
class Medicamento:
    def __init__(self, codigo, nombre, stock):
        self._codigo = codigo
        self.set_stock(stock)
        self.set_nombre(nombre)

    def consultar_medicamento(self):
        return f'{self._codigo} - {self._nombre} | Stock: {self._stock}'

    def get_codigo(self):
        return self._codigo

    def get_nombre(self):
        return self._nombre

    def get_stock(self):
        return self._stock

    def set_nombre(self, nombre):
        if not 2 <= len(nombre.strip()) <= 80:
            raise ValueError('El nombre del medicamento debe tener entre 2 y 80 caracteres')
        self._nombre = nombre

    def set_stock(self, stock):
        if not 0 <= stock <= STOCK_MAXIMO:
            raise ValueError(f'Stock fuera del rango 0 a {STOCK_MAXIMO}')
        self._stock = stock


# Patrón Factory para centralizar la creación de medicamentos.
class MedicamentoFactory:
    @staticmethod
    def crear_medicamento(codigo, nombre, stock):
        return Medicamento(codigo, nombre, stock)


# Patrón Singleton: un único inventario en todo el sistema.
class Inventario:
    _instancia = None

    def __new__(cls):
        if cls._instancia is None:
            cls._instancia = super().__new__(cls)
            cls._instancia._medicamentos = []
        return cls._instancia

    def registrar_medicamento(self, medicamento):
        self._medicamentos.append(medicamento)

    def consultar_stock(self):
        return list(map(lambda m: m.consultar_medicamento(), self._medicamentos))

    def total_unidades(self):
        return reduce(lambda total, m: total + m.get_stock(), self._medicamentos, 0)  # REDUCE


# Receta asociada a una atención; descuenta el stock al generarse.
class RecetaMedica:
    def __init__(self, codigo, atencion, medicamento, cantidad):
        if cantidad <= 0 or cantidad > medicamento.get_stock():
            raise ValueError('Cantidad inválida o stock insuficiente')
        self._codigo, self._atencion = codigo, atencion
        self._medicamento, self._cantidad = medicamento, cantidad
        medicamento.set_stock(medicamento.get_stock() - cantidad)

    @classmethod
    def restaurar(cls, codigo, atencion, medicamento, cantidad):
        """Reconstruye una receta guardada sin volver a descontar el stock."""
        receta = cls.__new__(cls)
        receta._codigo, receta._atencion = codigo, atencion
        receta._medicamento, receta._cantidad = medicamento, cantidad
        return receta

    def mostrar_receta(self):
        return f'{self._codigo} | {self._medicamento.get_nombre()} x {self._cantidad}'


pacientes, medicos, citas, atenciones, recetas = [], [], [], [], []
inventario = Inventario()


# Busca un registro por su código utilizando filter.
def buscar_por_codigo(lista, codigo):
    encontrado = next(filter(lambda x: x._codigo == codigo, lista), None)  # FILTER
    if encontrado is None:
        raise ValueError('No se encontró el código: ' + codigo)
    return encontrado


def existe_codigo(lista, codigo):
    return any(x._codigo == codigo for x in lista)


# ---------------------------------------------------------------------------
# Persistencia
# ---------------------------------------------------------------------------
class BaseDatos:
    ESQUEMA = """
    CREATE TABLE IF NOT EXISTS clave (id INTEGER PRIMARY KEY CHECK(id=1), valor BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS pacientes (codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL, dni_hash TEXT UNIQUE NOT NULL, ultimos TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS medicos (codigo TEXT PRIMARY KEY, nombre TEXT NOT NULL, especialidad TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS turnos (medico TEXT REFERENCES medicos(codigo), inicio TEXT, fin TEXT, PRIMARY KEY(medico,inicio,fin));
    CREATE TABLE IF NOT EXISTS citas (codigo TEXT PRIMARY KEY, paciente TEXT REFERENCES pacientes(codigo), medico TEXT REFERENCES medicos(codigo), fecha TEXT, hora TEXT, estado TEXT);
    CREATE TABLE IF NOT EXISTS atenciones (codigo TEXT PRIMARY KEY, cita TEXT UNIQUE REFERENCES citas(codigo), diagnostico TEXT, tipo TEXT);
    CREATE TABLE IF NOT EXISTS medicamentos (codigo TEXT PRIMARY KEY, nombre TEXT, stock INTEGER CHECK(stock BETWEEN 0 AND 100000));
    CREATE TABLE IF NOT EXISTS recetas (codigo TEXT PRIMARY KEY, atencion TEXT REFERENCES atenciones(codigo), medicamento TEXT REFERENCES medicamentos(codigo), cantidad INTEGER CHECK(cantidad>0));
    """
    # Orden de borrado: primero las tablas que dependen de otras.
    TABLAS = ('recetas', 'atenciones', 'citas', 'turnos', 'medicos', 'pacientes', 'medicamentos')

    def __init__(self, ruta):
        self.db = sqlite3.connect(ruta)
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript(self.ESQUEMA)

    def preparar_clave(self):
        """Carga la clave interna del DNI; en el primer uso la crea al azar."""
        global CLAVE
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO clave VALUES(1,?)', (secrets.token_bytes(32),))
        CLAVE = self.db.execute('SELECT valor FROM clave WHERE id=1').fetchone()[0]

    def guardar(self):
        """Guarda todo en una sola transacción: o se guarda completo o nada."""
        filas = {
            'pacientes': [(p.get_codigo(), p.get_nombre(), *p.get_dni_protegido()) for p in pacientes],
            'medicos': [(m._codigo, m._nombre, m._especialidad) for m in medicos],
            'turnos': [(m._codigo, t._inicio, t._fin) for m in medicos for t in m._turnos],
            'citas': [(c._codigo, c._paciente.get_codigo(), c._medico._codigo, c._fecha, c._hora, c._estado)
                      for c in citas],
            'atenciones': [(a._codigo, a._cita._codigo, a._diagnostico, a._tipo) for a in atenciones],
            'medicamentos': [(m.get_codigo(), m.get_nombre(), m.get_stock()) for m in inventario._medicamentos],
            'recetas': [(r._codigo, r._atencion._codigo, r._medicamento.get_codigo(), r._cantidad)
                        for r in recetas],
        }
        with self.db:
            for tabla in self.TABLAS:
                self.db.execute(f'DELETE FROM {tabla}')
            # Se inserta en orden inverso para respetar las claves foráneas.
            for tabla in reversed(self.TABLAS):
                if filas[tabla]:
                    marcas = ','.join('?' * len(filas[tabla][0]))
                    self.db.executemany(f'INSERT INTO {tabla} VALUES({marcas})', filas[tabla])

    def _leer(self, tabla):
        return self.db.execute(f'SELECT * FROM {tabla} ORDER BY rowid')

    def cargar(self):
        for lista in (pacientes, medicos, citas, atenciones, recetas, inventario._medicamentos):
            lista.clear()
        for fila in self._leer('pacientes'):
            pacientes.append(Paciente.restaurar(*fila))
        for fila in self._leer('medicos'):
            medicos.append(Medico(*fila))
        for medico, inicio, fin in self._leer('turnos'):
            buscar_por_codigo(medicos, medico).asignar_turno(Turno(inicio, fin))
        for codigo, paciente, medico, fecha, hora, estado in self._leer('citas'):
            citas.append(Cita(codigo, buscar_por_codigo(pacientes, paciente),
                              buscar_por_codigo(medicos, medico), fecha, hora, estado))
        for codigo, cita, diagnostico, tipo in self._leer('atenciones'):
            atencion = AtencionMedica(codigo, buscar_por_codigo(citas, cita), diagnostico, tipo)
            atenciones.append(atencion)
            atencion._cita._paciente.get_historia().agregar_atencion(atencion)
        for fila in self._leer('medicamentos'):
            inventario.registrar_medicamento(MedicamentoFactory.crear_medicamento(*fila))
        for codigo, atencion, medicamento, cantidad in self._leer('recetas'):
            recetas.append(RecetaMedica.restaurar(
                codigo, buscar_por_codigo(atenciones, atencion),
                buscar_por_codigo(inventario._medicamentos, medicamento), cantidad))


# ---------------------------------------------------------------------------
# Interfaz gráfica
# ---------------------------------------------------------------------------
# Construye la interfaz y conecta botones con las operaciones.
class SeleccionRequerida(ValueError):
    pass


def aplicar_estilo(ventana):
    """Colores, letras y botones compartidos por todas las pantallas."""
    ventana.configure(bg=COLOR_FONDO)
    estilo = ttk.Style(ventana)
    estilo.theme_use('clam')
    estilo.configure('.', background=COLOR_FONDO, foreground=COLOR_TEXTO, font=(FUENTE, 9),
                     bordercolor=COLOR_BORDE, lightcolor=COLOR_BORDE, darkcolor=COLOR_BORDE)
    estilo.configure('TLabelframe', padding=8)
    estilo.configure('TLabelframe.Label', foreground=COLOR_PRIMARIO, font=(FUENTE, 10, 'bold'))
    estilo.configure('TButton', background='white', padding=(8, 5))
    estilo.map('TButton', background=[('active', COLOR_SUAVE_FONDO)])
    estilo.configure('Principal.TButton', background=COLOR_PRIMARIO, foreground='white',
                     font=(FUENTE, 9, 'bold'))
    estilo.map('Principal.TButton', background=[('active', COLOR_MENU)])
    estilo.configure('Peligro.TButton', foreground=COLOR_PELIGRO)
    estilo.map('Peligro.TButton', background=[('active', '#f6e3df')])
    for campo in ('TEntry', 'TCombobox'):
        estilo.configure(campo, fieldbackground='white', padding=3)
        estilo.map(campo, bordercolor=[('focus', COLOR_PRIMARIO)])
    estilo.map('TEntry', fieldbackground=[('readonly', COLOR_SUAVE_FONDO)])
    estilo.map('TCombobox', fieldbackground=[('readonly', 'white')],
               selectbackground=[('readonly', 'white')], selectforeground=[('readonly', COLOR_TEXTO)])
    estilo.configure('Treeview', background='white', fieldbackground='white', rowheight=22)
    estilo.map('Treeview', background=[('selected', COLOR_PRIMARIO)], foreground=[('selected', 'white')])
    estilo.configure('Treeview.Heading', background=COLOR_SUAVE_FONDO, font=(FUENTE, 9, 'bold'))
    estilo.configure('Titulo.TLabel', font=(FUENTE, 17, 'bold'))
    estilo.configure('Cifra.TLabel', font=(FUENTE, 22, 'bold'), foreground=COLOR_PRIMARIO)


class MenuLateral(ttk.Frame):
    """Navegación vertical con páginas intercambiables, sin pestañas superiores."""
    def __init__(self, padre):
        super().__init__(padre)
        self.paginas = []
        self.botones = []
        self.actual = None
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.menu = tk.Frame(self, bg=COLOR_MENU, width=185)
        self.menu.grid(row=0, column=0, sticky='ns')
        self.menu.grid_propagate(False)
        tk.Label(self.menu, text='SistemaRural-PE', bg=COLOR_MENU, fg='white',
                 font=(FUENTE, 12, 'bold')).pack(anchor='w', padx=18, pady=(18, 14))
        self.contenido = ttk.Frame(self)
        self.contenido.grid(row=0, column=1, sticky='nsew')
        self.contenido.rowconfigure(0, weight=1)
        self.contenido.columnconfigure(0, weight=1)

    def add(self, pagina, text):
        self.paginas.append(pagina)
        pagina.grid(in_=self.contenido, row=0, column=0, sticky='nsew')
        boton = tk.Button(self.menu, text=text, anchor='w', padx=14, pady=5,
                          bg=COLOR_MENU, fg='white', activebackground=COLOR_PRIMARIO,
                          activeforeground='white', relief='flat', bd=0,
                          font=(FUENTE, 10, 'bold'), cursor='hand2',
                          command=lambda: self.select(pagina))
        boton.pack(fill='x', padx=6, pady=2)
        self.botones.append(boton)
        if self.actual is None:
            self.select(pagina)

    def select(self, pagina=None):
        if pagina is None:
            return self.actual
        self.actual = pagina
        pagina.tkraise()
        for p, b in zip(self.paginas, self.botones):
            activo = p is pagina  # La sección abierta se une visualmente con el contenido
            b.configure(bg=COLOR_FONDO if activo else COLOR_MENU,
                        fg=COLOR_TEXTO if activo else 'white')
        return pagina

    def index(self, pagina):
        return self.paginas.index(pagina)

    def ordenar_menu(self):
        for boton in self.botones:
            boton.pack_forget()
        for i in (3, 0, 1, 2, 4):
            self.botones[i].pack(fill='x', padx=6, pady=2)


class InterfazSistemaRural:
    def __init__(self, ventana, base, usuario):
        self.base = base
        self.usuario = usuario
        self.ventana = ventana
        self.entradas = {}
        self._configurar_ventana()
        cuerpo = ttk.Frame(self.ventana, padding=5)
        cuerpo.pack(fill='both', expand=True)
        cuerpo.columnconfigure(0, weight=1)
        cuerpo.rowconfigure(0, weight=1)
        self.notebook = MenuLateral(cuerpo)
        self.notebook.grid(row=0,column=0,sticky='nsew')
        self.tabs = [ttk.Frame(self.notebook.contenido,padding=8) for _ in range(3)]
        for tab, titulo in zip(self.tabs, ('Admisión','Consulta Médica','Gestión Interna')):
            self.notebook.add(tab,text=titulo)
            for col in range(2): tab.columnconfigure(col,weight=1)
        self._crear_formularios(cuerpo)
        self._crear_resultados(cuerpo)
        self._crear_tabla_citas(self.tabs[0])
        self._crear_pie()
        self.actualizar_citas()
        self.refrescar()
        self.crear_panel()

    # ----- Construcción de la pantalla -----
    def _configurar_ventana(self):
        v = self.ventana
        v.title('SistemaRural-PE')
        ancho = min(1200, v.winfo_screenwidth() - 20)
        alto = min(800, v.winfo_screenheight() - 80)
        v.geometry(f'{ancho}x{alto}')
        aplicar_estilo(v)
        cabecera = tk.Frame(v, bg='white', padx=18, pady=10)
        cabecera.pack(fill='x')
        tk.Label(cabecera, text='Puesto de Salud Chontapaccha', bg='white', fg=COLOR_TEXTO,
                 font=(FUENTE, 15, 'bold')).pack(side='left')
        tk.Label(cabecera, text='Pacientes, citas y atenciones médicas', bg='white', fg=COLOR_SUAVE,
                 font=(FUENTE, 10)).pack(side='right')
        tk.Frame(v, bg=COLOR_ACENTO, height=3).pack(fill='x')

    def tiene_permiso(self, modulo):
        rol = getattr(self, 'rol', 'Administrador')
        return modulo in ROLES[rol]

    def _crear_formularios(self, cuerpo):
        # Cada botón: (texto, acción, modifica_datos)
        self.grupo(self.tabs[0], 'Datos generales del paciente', 0, 0,
                   [('Nombre completo', 'p_nombre'), ('DNI (8 dígitos)', 'p_dni'), ('Código automático', 'p_codigo'), ('Seleccionar paciente', 'p_sel')],
                   [('Registrar', self.registrar_paciente, True),
                    ('Actualizar', self.actualizar_paciente, True),
                    ('Ver pacientes', self.ver_pacientes, False),
                    ('Eliminar', self.eliminar_paciente, True)])
        self.grupo(self.tabs[2], 'Médicos y turnos', 0, 0,
                   [('Código médico', 'd_codigo'), ('Nombre', 'd_nombre'), ('Especialidad', 'd_especialidad'),
                    ('Inicio HH:MM', 'd_inicio'), ('Fin HH:MM', 'd_fin'), ('Seleccionar médico', 'd_sel')],
                   [('Registrar / asignar turno', self.registrar_medico, True),
                    ('Consultar turnos', self.turnos, False),
                    ('Editar', self.editar_medico, True),
                    ('Eliminar', self.eliminar_medico, True)])
        self.grupo(self.tabs[0], 'Datos de la cita', 0, 1,
                   [('Código cita', 'c_codigo'), ('Código paciente', 'c_paciente'), ('Código médico', 'c_medico'),
                    ('Fecha DD/MM/AAAA', 'c_fecha'), ('Hora HH:MM', 'c_hora'), ('Seleccionar cita', 'c_sel')],
                   [('Agendar cita', self.agendar, True),
                    ('Cancelar cita', self.cancelar, True),
                    ('Editar', self.editar_cita, True),
                    ('Eliminar', self.eliminar_cita, True)])
        self.grupo(self.tabs[1], 'Atenciones médicas', 0, 0,
                   [('Código cita', 'a_cita'), ('Tipo de atención', 'a_tipo'), ('Diagnóstico', 'a_diag'), ('Código atención', 'a_codigo')],
                   [('Registrar atención', self.atender, True)])
        acciones_busqueda = [('Buscar paciente', self.buscar, False)]
        if self.tiene_permiso('Consulta médica'):
            acciones_busqueda.append(('Consultar historia', self.historia, False))
        # Quien no entra a Admisión (médico) tiene la búsqueda en Consulta Médica.
        if self.tiene_permiso('Admisión'):
            self.grupo(self.tabs[0], 'Búsqueda e historia clínica', 1, 0,
                       [('Código paciente', 'b_codigo'), ('DNI', 'b_dni'), ('Nombre o apellido', 'b_nombre')],
                       acciones_busqueda)
        else:
            self.grupo(self.tabs[1], 'Búsqueda e historia clínica', 1, 0,
                       [('Código paciente', 'b_codigo'), ('DNI', 'b_dni'), ('Nombre o apellido', 'b_nombre')],
                       acciones_busqueda)
        self.grupo(self.tabs[2], 'Medicamentos e inventario', 0, 1,
                   [('Código medicamento', 'm_codigo'), ('Nombre', 'm_nombre'), ('Stock', 'm_stock'), ('Seleccionar medicamento', 'm_sel')],
                   [('Registrar', self.registrar_medicamento, True),
                    ('Inventario', self.consultar_inventario, False),
                    ('Buscar', self.buscar_medicamento, False),
                    ('Editar', self.editar_medicamento, True),
                    ('Eliminar', self.eliminar_medicamento, True)])
        self.grupo(self.tabs[1], 'Recetas médicas', 0, 1,
                   [('Código atención', 'r_atencion'), ('Código medicamento', 'r_medicamento'),
                    ('Cantidad', 'r_cantidad'), ('Código receta', 'r_codigo')],
                   [('Generar receta', self.generar_receta, True),
                    ('Ver recetas', self.ver_recetas, False)])

    def _crear_resultados(self, cuerpo):
        # Conserva el último resultado para auditoría, sin panel inferior visible.
        self.resultado = tk.Text(cuerpo, state='disabled')

    def _crear_tabla_citas(self, cuerpo):
        zona = ttk.Frame(cuerpo)
        zona.grid(row=2, column=0, columnspan=2, sticky='new', padx=5, pady=8)
        cuerpo.rowconfigure(2, weight=0)
        zona.columnconfigure(0, weight=1)
        marco = ttk.LabelFrame(zona, text='Citas agendadas', padding=6)
        marco.grid(row=0, column=0, sticky='new', padx=(0,12))
        columnas = {'codigo':'Código','paciente':'Paciente','medico':'Médico',
                    'fecha':'Fecha','hora':'Hora','estado':'Estado'}
        tabla_marco = ttk.Frame(marco)
        tabla_marco.pack(fill='x')
        self.tabla = ttk.Treeview(tabla_marco, columns=tuple(columnas), show='headings', height=5)
        for columna, titulo in columnas.items():
            self.tabla.heading(columna, text=titulo)
            self.tabla.column(columna, width=100 if columna in ('paciente','medico') else 75, minwidth=50)
        self.tabla.pack(side='left', fill='x', expand=True)
        barra = ttk.Scrollbar(tabla_marco, command=self.tabla.yview)
        barra.pack(side='right', fill='y')
        self.tabla.configure(yscrollcommand=barra.set)
        self.tabla.bind('<<TreeviewSelect>>', self.seleccionar)
        panel = ttk.Frame(zona, padding=8)
        panel.grid(row=0, column=1, sticky='n')
        self.foto_citas = tk.PhotoImage(data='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').subsample(2,2)
        ttk.Label(panel, image=self.foto_citas).pack()
        self.resumen_citas = ttk.Label(panel, text='')
        self.resumen_citas.pack()

    def _crear_pie(self):
        pie = ttk.Frame(self.ventana)
        pie.pack(fill='x', padx=8, pady=3)
        ttk.Button(pie, text='Archivos PDF', command=lambda: self.notebook.select(self.reportes_tab)).pack(side='right', padx=4)
        ttk.Button(pie, text='Limpiar campos', command=self.limpiar).pack(side='right')
        ttk.Button(pie, text='Estadísticas',
                   command=lambda: self.ejecutar(self.estadisticas, False)).pack(side='right', padx=4)
        ttk.Label(pie, text=f'Usuario: {self.usuario} • Prototipo académico • '
                            'Solo datos ficticios • SQLite local').pack(side='left')

    def grupo(self, padre, titulo, fila, columna, campos, acciones):
        marco = ttk.LabelFrame(padre, text=titulo, padding=3)
        marco.grid(row=fila, column=columna, sticky='nsew', padx=3, pady=2)
        for i, (texto, clave) in enumerate(campos):
            r, c = divmod(i, 2)
            c *= 2
            ttk.Label(marco, text=texto).grid(row=r*2, column=c, columnspan=2, sticky='w', padx=2, pady=1)
            self.entradas[clave] = self._crear_entrada(marco, clave)
            self.entradas[clave].grid(row=r*2+1, column=c, columnspan=2, sticky='ew', padx=2, pady=1)
            marco.columnconfigure(c + 1, weight=1)
        botones = ttk.Frame(marco)
        botones.grid(row=2*((len(campos) + 1) // 2), column=0, columnspan=4, sticky='ew', pady=(3, 0))
        for i, (texto, accion, modifica) in enumerate(acciones):
            tipo = ('Principal.TButton' if i == 0 else
                    'Peligro.TButton' if texto.startswith('Eliminar') else 'TButton')
            ttk.Button(botones, text=texto, style=tipo,
                       command=lambda f=accion, m=modifica: self.ejecutar(f, m)).grid(row=i//3, column=i%3, sticky='ew', padx=2, pady=2)

    CODIGOS = {'p_codigo':('pacientes','P'), 'd_codigo':('medicos','M'), 'c_codigo':('citas','C'), 'a_codigo':('atenciones','A'), 'm_codigo':('medicamentos','F'), 'r_codigo':('recetas','R')}
    COMBOS = {'p_sel':'pacientes','d_sel':'medicos','c_sel':'citas','m_sel':'medicamentos','c_paciente':'pacientes','c_medico':'medicos','a_cita':'citas','r_atencion':'atenciones','r_medicamento':'medicamentos','b_codigo':'pacientes'}

    def siguiente(self, clave, reservar=False):
        tabla, prefijo = self.CODIGOS[clave]
        db = self.base.db
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS consecutivos (tipo TEXT PRIMARY KEY, numero INTEGER NOT NULL)')
            mayor = db.execute(f'SELECT COALESCE(MAX(CAST(SUBSTR(codigo,2) AS INTEGER)),0) FROM {tabla}').fetchone()[0]
            fila = db.execute('SELECT numero FROM consecutivos WHERE tipo=?',(tabla,)).fetchone()
            n = max(mayor, fila[0] if fila else 0)+1
            if n>9999: raise ValueError('Se agotaron los códigos de '+tabla)
            if reservar: db.execute('INSERT OR REPLACE INTO consecutivos VALUES (?,?)',(tabla,n))
        return f'{prefijo}{n:04d}'

    def refrescar(self):
        for clave, tabla in self.COMBOS.items():
            filas = self.base.db.execute(f'SELECT * FROM {tabla} ORDER BY codigo').fetchall()
            if clave == 'a_cita': filas = [f for f in filas if f[5] == 'Programada']
            opciones = [f'{f[0]} - {f[1]}' + (f' | Stock: {f[2]}' if clave == 'r_medicamento' else '') for f in filas]
            w=self.entradas[clave]; anterior=w.get(); w['values']=opciones
            codigo_anterior = anterior.split(' - ',1)[0]
            w.set(next((v for v in opciones if v.split(' - ',1)[0] == codigo_anterior), ''))
        for clave in self.CODIGOS:
            if not self.valor(clave): self.poner(clave,self.codigo_disponible(clave))

    def cargar_seleccion(self, clave):
        codigo=self.valor(clave)
        if not codigo: return
        if clave=='p_sel':
            p=buscar_por_codigo(pacientes,codigo)
            self.poner('p_codigo',codigo); self.poner('p_nombre',p.get_nombre()); self.poner('p_dni','')
        elif clave=='d_sel':
            m=buscar_por_codigo(medicos,codigo)
            for k,v in [('d_codigo',codigo),('d_nombre',m._nombre),('d_especialidad',m._especialidad),('d_inicio',''),('d_fin','')]: self.poner(k,v)
        elif clave=='m_sel':
            self.poner('m_codigo',codigo); self.buscar_medicamento()
        elif clave=='c_sel':
            c=buscar_por_codigo(citas,codigo)
            for k,v in [('c_codigo',codigo),('c_paciente',c._paciente.get_codigo()),('c_medico',c._medico._codigo),('c_fecha',c._fecha),('c_hora',c._hora)]: self.poner(k,v)

    def _crear_entrada(self, marco, clave):
        if clave in self.COMBOS:
            w=ttk.Combobox(marco,state='readonly',width=23)
            if clave.endswith('_sel'): w.bind('<<ComboboxSelected>>',lambda e:self.cargar_seleccion(clave))
            return w
        if clave in self.CODIGOS:
            return ttk.Entry(marco,state='readonly',width=15)
        limite=LIMITES_CAMPOS.get(clave,5)
        def permitido(texto):
            if len(texto)>limite: return False
            if clave in ('m_stock','r_cantidad') and texto and texto.isascii() and texto.isdigit() and int(texto)>STOCK_MAXIMO: return False
            if clave in ('p_nombre','d_nombre'): return all(c.isalpha() or c in " -'’" for c in texto)
            if clave in ('c_hora','d_inicio','d_fin'): return all(c in '0123456789:' for c in texto)
            if clave=='c_fecha': return all(c in '0123456789/' for c in texto)
            return clave not in CAMPOS_NUMERICOS or not texto or (texto.isascii() and texto.isdigit())
        return ttk.Entry(marco,width=20,validate='key',validatecommand=(self.ventana.register(permitido),'%P'),show='*' if clave in CAMPOS_OCULTOS else '')

    def valor(self, clave):
        texto=self.entradas[clave].get().strip()
        return texto.split(' - ',1)[0] if clave in self.COMBOS else texto

    def poner(self, clave, texto):
        w=self.entradas[clave]
        if clave in self.COMBOS:
            w.set(next((v for v in w['values'] if v.split(' - ',1)[0]==texto),'')); return
        if clave in self.CODIGOS: w.configure(state='normal')
        w.delete(0,'end'); w.insert(0,texto)
        if clave in self.CODIGOS: w.configure(state='readonly')

    def mostrar(self, texto):
        self.resultado.configure(state='normal')
        self.resultado.delete('1.0', 'end')
        self.resultado.insert('1.0', texto)
        self.resultado.configure(state='disabled')
        if texto and not texto.startswith(('ERROR:', 'Seleccione')) and texto != 'Campos limpiados':
            messagebox.showinfo('SistemaRural-PE', texto, parent=self.ventana)

    def ejecutar(self, accion, modifica=True):
        """Ejecuta una acción, guarda si modificó datos y deshace los cambios si falla."""
        try:
            mensaje = accion()
            if modifica:
                self.base.guardar()
                self.actualizar_citas()
                self.refrescar()
                self.actualizar_panel()
                self.limpiar_formulario(accion.__name__)
            self.mostrar(mensaje or 'Operación realizada')
        except SeleccionRequerida as error:
            messagebox.showinfo('Aviso', str(error), parent=self.ventana)
            self.mostrar(str(error))
        except (ValueError, TypeError, sqlite3.Error) as error:
            self.base.cargar()  # Recupera el último estado guardado
            self.actualizar_citas()
            self.refrescar()
            self.mostrar('ERROR: ' + str(error))
            messagebox.showwarning('Aviso', str(error), parent=self.ventana)

    def datos(self, *claves):
        valores = [self.valor(k) for k in claves]
        if not all(valores):
            raise ValueError('Completa los campos requeridos')
        for clave, texto in zip(claves, valores):
            if clave.endswith('_codigo') and not codigo_valido(texto):
                raise ValueError('Código inválido: una letra y cuatro números')
        return valores

    def seleccionado(self, lista, clave):
        """Devuelve el registro cuyo código está escrito en el campo indicado."""
        codigo = self.valor(clave)
        registro = next((x for x in lista if x._codigo == codigo), None)
        if registro is None:
            raise SeleccionRequerida('Seleccione primero un registro')
        return registro

    # ----- Pacientes -----
    def generar_codigo_paciente(self):
        return self.siguiente('p_codigo', True)

    def registrar_paciente(self):
        nombre, dni = self.datos('p_nombre', 'p_dni')
        validar_dni(dni)
        if not nombre_valido(nombre):
            raise ValueError('Nombre del paciente inválido')
        if self.base.db.execute('SELECT 1 FROM pacientes WHERE dni_hash=?',(huella(dni),)).fetchone() or any(p.coincide_dni(dni) for p in pacientes):
            raise ValueError('El DNI ya está registrado')
        codigo = self.generar_codigo_paciente()
        pacientes.append(Paciente(codigo, nombre, dni))
        self.poner('p_codigo', codigo)
        self.poner('p_dni', '')
        return f'Paciente registrado: {nombre} | Código: {codigo} | DNI: {pacientes[-1].get_dni()}'

    def actualizar_paciente(self):
        paciente = self.seleccionado(pacientes, 'p_codigo')
        nombre, = self.datos('p_nombre')
        dni = self.valor('p_dni')  # Opcional: vacío significa "no cambiar"
        if dni:
            validar_dni(dni)
            if any(p is not paciente and p.coincide_dni(dni) for p in pacientes):
                raise ValueError('DNI duplicado')
        paciente.set_nombre(nombre)
        if dni:
            paciente.set_dni(dni)
        self.poner('p_dni', '')
        return 'Paciente actualizado'

    def ver_pacientes(self):
        return '\n'.join(map(lambda p: p.consultar_datos(), pacientes)) or 'Sin pacientes'

    def eliminar_paciente(self):
        paciente = self.seleccionado(pacientes, 'p_codigo')
        seguimiento = self.base.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='seguimientos'").fetchone() and self.base.db.execute(
            'SELECT 1 FROM seguimientos WHERE paciente=?', (paciente.get_codigo(),)).fetchone()
        return self.eliminar(pacientes, paciente,
                             seguimiento or any(c._paciente is paciente for c in citas))

    # ----- Búsqueda e historia -----
    def coincidencias_pacientes(self):
        codigo, dni, nombre = (self.valor(k) for k in ('b_codigo','b_dni','b_nombre'))
        if not any((codigo,dni,nombre)):
            raise ValueError('Ingresa código, DNI o nombre')
        if dni and not re.fullmatch(r'[0-9]{8}',dni):
            raise ValueError('Escribe los 8 dígitos del DNI')
        import unicodedata
        def normalizar(t):
            return ''.join(c for c in unicodedata.normalize('NFD',t.casefold()) if not unicodedata.combining(c))
        encontrados = [p for p in pacientes if (not codigo or p.get_codigo().upper()==codigo.upper()) and (not dni or p.coincide_dni(dni)) and (not nombre or normalizar(nombre) in normalizar(p.get_nombre()))]
        if not encontrados:
            raise ValueError('Paciente no encontrado. Revisa o limpia los filtros.')
        return encontrados

    def paciente_buscado(self):
        encontrados = self.coincidencias_pacientes()
        if len(encontrados) != 1:
            raise ValueError('Hay varios pacientes. Selecciona un código para continuar.')
        return encontrados[0]

    def buscar(self):
        encontrados = self.coincidencias_pacientes()
        if len(encontrados) > 1:
            return '\n'.join(p.consultar_datos() for p in encontrados)
        paciente = encontrados[0]
        self.poner('p_codigo', paciente.get_codigo())
        self.poner('p_nombre', paciente.get_nombre())
        self.poner('p_dni', '')
        self.poner('b_dni', '')
        self.poner('p_sel', paciente.get_codigo())
        return paciente.consultar_datos()

    def historia(self):
        if not self.tiene_permiso('Consulta médica'):
            raise ValueError('Su rol no puede consultar historias clínicas')
        paciente = self.paciente_buscado()
        return f'{paciente.consultar_datos()}\n{paciente.get_historia().consultar_historia()}'

    # ----- Médicos -----
    def datos_medico(self):
        codigo, nombre, especialidad = self.datos('d_codigo', 'd_nombre', 'd_especialidad')
        if not nombre_valido(nombre):
            raise ValueError('Nombre de médico inválido')
        return codigo, nombre, especialidad

    def registrar_medico(self):
        codigo, nombre, especialidad = self.datos_medico()
        inicio, fin = map(normalizar_hora, self.datos('d_inicio', 'd_fin'))
        turno = Turno(inicio, fin)
        medico = next((m for m in medicos if m._codigo == codigo), None)
        if medico is None:
            codigo = self.siguiente('d_codigo', True)
            medico = Medico(codigo, nombre, especialidad)
            medicos.append(medico)
            self.poner('d_codigo',codigo)
        elif (medico._nombre, medico._especialidad) != (nombre, especialidad):
            raise ValueError('Código de médico ya registrado con otros datos')
        medico.asignar_turno(turno)
        return 'Médico y turno registrados'

    def turnos(self):
        return '\n'.join(
            f'{m._codigo} | {m._nombre} | {m._especialidad} | {", ".join(m.consultar_disponibilidad())}'
            for m in medicos) or 'Sin médicos'

    def editar_medico(self):
        medico = self.seleccionado(medicos, 'd_codigo')
        codigo, nombre, especialidad = self.datos_medico()
        medico._nombre, medico._especialidad = nombre, especialidad
        return 'Médico actualizado'

    def eliminar_medico(self):
        medico = self.seleccionado(medicos, 'd_codigo')
        return self.eliminar(medicos, medico, any(c._medico is medico for c in citas))

    # ----- Citas -----
    def datos_cita(self, cita_actual=None):
        """Lee y valida el formulario. cita_actual se ignora al buscar cruces (edición)."""
        codigo, cod_paciente, cod_medico, fecha, hora = self.datos(
            'c_codigo', 'c_paciente', 'c_medico', 'c_fecha', 'c_hora')
        fecha, hora = normalizar_fecha(fecha), normalizar_hora(hora)
        momento = datetime.strptime(f'{fecha} {hora}', f'{FORMATO_FECHA} {FORMATO_HORA}')
        if momento < datetime.now():
            raise ValueError('La cita debe ser futura')
        paciente = buscar_por_codigo(pacientes, cod_paciente)
        medico = buscar_por_codigo(medicos, cod_medico)
        otras = [c for c in citas if c is not cita_actual]
        if existe_codigo(otras, codigo):
            raise ValueError('Código de cita duplicado')
        if not medico.atiende_a_las(hora):
            raise ValueError('Médico fuera de turno')
        if any(c._estado != 'Cancelada' and c._fecha == fecha and c._hora == hora
               and (c._medico is medico or c._paciente is paciente) for c in otras):
            raise ValueError('Horario ocupado')
        return codigo, paciente, medico, fecha, hora

    def agendar(self):
        self.poner('c_codigo',self.siguiente('c_codigo'))
        _, p, m, f, h = self.datos_cita()
        cita = Cita(self.siguiente('c_codigo',True),p,m,f,h)
        citas.append(cita)
        return 'Cita agendada: ' + cita._codigo

    def editar_cita(self):
        cita = self.seleccionado(citas, 'c_codigo')
        if not cita.esta_programada():
            raise ValueError('Solo se editan citas programadas')
        _, cita._paciente, cita._medico, cita._fecha, cita._hora = self.datos_cita(cita)
        return 'Cita actualizada: ' + cita._codigo

    def cancelar(self):
        self.seleccionado(citas, 'c_codigo').cancelar()
        return 'Cita cancelada'

    def eliminar_cita(self):
        cita = self.seleccionado(citas, 'c_codigo')
        return self.eliminar(citas, cita, any(a._cita is cita for a in atenciones))

    def actualizar_citas(self):
        if hasattr(self, 'resumen_citas'):
            self.resumen_citas.configure(text=f'Pendientes: {sum(c.esta_programada() for c in citas)} | Atendidas: {sum(c._estado.lower() == "atendida" for c in citas)}')
        self.tabla.delete(*self.tabla.get_children())
        for c in citas:
            self.tabla.insert('', 'end', values=(
                c._codigo, c._paciente.get_nombre(), c._medico._nombre, c._fecha, c._hora, c._estado))

    def seleccionar(self, _evento):
        """Al hacer clic en una cita, copia sus datos a los formularios."""
        seleccion = self.tabla.selection()
        if not seleccion:
            return
        cita = buscar_por_codigo(citas, str(self.tabla.item(seleccion[0], 'values')[0]))
        for clave, texto in (('c_sel', cita._codigo), ('c_codigo', cita._codigo), ('a_cita', cita._codigo),
                             ('c_paciente', cita._paciente.get_codigo()), ('c_medico', cita._medico._codigo),
                             ('c_fecha', cita._fecha), ('c_hora', cita._hora)):
            self.poner(clave, texto)

    # ----- Atenciones -----
    def atender(self):
        cod_cita, tipo, diagnostico = self.datos('a_cita', 'a_tipo', 'a_diag')
        cita = buscar_por_codigo(citas, cod_cita)
        cita.marcar_atendida()
        atencion = AtencionMedica(self.siguiente('a_codigo',True), cita,
                                  cita._medico.diagnosticar(diagnostico), tipo)
        atenciones.append(atencion)
        cita._paciente.get_historia().agregar_atencion(atencion)
        self.poner('a_codigo', atencion._codigo)
        return 'Atención registrada: ' + atencion._codigo

    # ----- Medicamentos -----
    def registrar_medicamento(self):
        _, nombre, stock = self.datos('m_codigo', 'm_nombre', 'm_stock')
        codigo=self.siguiente('m_codigo')
        medicamento=MedicamentoFactory.crear_medicamento(codigo, nombre, int(stock))
        self.siguiente('m_codigo',True)  # Se reserva solo si los datos son válidos
        self.poner('m_codigo',codigo)
        inventario.registrar_medicamento(medicamento)
        return 'Medicamento registrado'

    def consultar_inventario(self):
        lineas = inventario.consultar_stock()
        if not lineas:
            return 'Inventario vacío'
        return '\n'.join(lineas + [f'Total de unidades: {inventario.total_unidades()}'])

    def buscar_medicamento(self):
        medicamento = self.seleccionado(inventario._medicamentos, 'm_codigo')
        self.poner('m_nombre', medicamento.get_nombre())
        self.poner('m_stock', str(medicamento.get_stock()))
        return medicamento.consultar_medicamento()

    def editar_medicamento(self):
        medicamento = self.seleccionado(inventario._medicamentos, 'm_codigo')
        codigo, nombre, stock = self.datos('m_codigo', 'm_nombre', 'm_stock')
        medicamento.set_stock(int(stock))
        medicamento.set_nombre(nombre)
        return 'Medicamento actualizado'

    def eliminar_medicamento(self):
        medicamento = self.seleccionado(inventario._medicamentos, 'm_codigo')
        return self.eliminar(inventario._medicamentos, medicamento,
                             any(r._medicamento is medicamento for r in recetas))

    # ----- Recetas -----
    def generar_receta(self):
        cod_atencion, cod_medicamento, cantidad = self.datos('r_atencion', 'r_medicamento', 'r_cantidad')
        atencion = buscar_por_codigo(atenciones, cod_atencion)
        medicamento = buscar_por_codigo(inventario._medicamentos, cod_medicamento)
        if not 0 < int(cantidad) <= medicamento.get_stock():
            raise ValueError('Cantidad inválida o stock insuficiente')
        receta = RecetaMedica(self.siguiente('r_codigo',True), atencion, medicamento, int(cantidad))
        recetas.append(receta)
        return f'{receta.mostrar_receta()} | Stock restante: {medicamento.get_stock()}'

    def ver_recetas(self):
        return '\n'.join(map(
            lambda r: f'{r.mostrar_receta()} | Atención: {r._atencion._codigo}', recetas)) or 'Sin recetas'

    # ----- Generales -----
    def eliminar(self, lista, objeto, dependencias):
        if dependencias:
            raise ValueError('No se puede eliminar: existen registros relacionados')
        if not messagebox.askyesno('Confirmar', '¿Eliminar definitivamente este registro de prueba?',
                                   parent=self.ventana):
            return 'Operación cancelada'
        lista.remove(objeto)
        return 'Registro eliminado'

    def codigo_disponible(self, clave):
        try:
            return self.siguiente(clave)
        except ValueError:
            return ''

    def limpiar_formulario(self, accion):
        grupos = {
            'registrar_paciente': ('p_', 'p_nombre'), 'actualizar_paciente': ('p_', 'p_nombre'),
            'eliminar_paciente': ('p_', 'p_nombre'), 'registrar_medico': ('d_', 'd_nombre'),
            'editar_medico': ('d_', 'd_nombre'), 'eliminar_medico': ('d_', 'd_nombre'),
            'agendar': ('c_', 'c_paciente'), 'editar_cita': ('c_', 'c_paciente'),
            'cancelar': ('c_', 'c_paciente'), 'eliminar_cita': ('c_', 'c_paciente'),
            'atender': ('a_', 'a_cita'), 'registrar_medicamento': ('m_', 'm_nombre'),
            'editar_medicamento': ('m_', 'm_nombre'), 'eliminar_medicamento': ('m_', 'm_nombre'),
            'generar_receta': ('r_', 'r_atencion'),
        }
        if accion not in grupos:
            return
        prefijo, primero = grupos[accion]
        for clave in self.entradas:
            if clave.startswith(prefijo):
                self.poner(clave, self.codigo_disponible(clave) if clave in self.CODIGOS else '')
        self.entradas[primero].focus_set()

    def limpiar(self):
        for clave in self.entradas: self.poner(clave,'')
        self.refrescar()
        seleccion = self.tabla.selection()
        if seleccion: self.tabla.selection_remove(*seleccion)
        indice = self.notebook.index(self.notebook.select())
        if indice < 3:
            primero = ('p_nombre', 'a_cita', 'd_nombre')[indice]
            self.entradas[primero].focus_set()
        self.mostrar('Campos limpiados')

    def crear_panel(self):
        self.inicio_tab = ttk.Frame(self.notebook.contenido, padding=18)
        self.notebook.add(self.inicio_tab, text='Inicio / Panel')
        ttk.Label(self.inicio_tab, text='Resumen general', style='Titulo.TLabel').pack(anchor='w', pady=10)
        tarjetas = ttk.Frame(self.inicio_tab)
        tarjetas.pack(fill='x')
        self.indicadores = []
        for i, titulo in enumerate(('Pacientes', 'Médicos', 'Citas programadas', 'Atenciones', 'Medicamentos', 'Recetas')):
            marco = ttk.LabelFrame(tarjetas, text=titulo, padding=6)
            marco.grid(row=i//3, column=i%3, sticky='nsew', padx=4, pady=4)
            tarjetas.columnconfigure(i%3, weight=1)
            valor = ttk.Label(marco, text='0', style='Cifra.TLabel')
            valor.pack()
            self.indicadores.append(valor)
        zona = ttk.Frame(self.inicio_tab)
        zona.pack(fill='x', pady=12)
        zona.columnconfigure(0, weight=1)
        marco = ttk.LabelFrame(zona, text='Agenda semanal', padding=6)
        marco.grid(row=0,column=0,sticky='new')
        self.semana = datetime.now().date() - timedelta(days=datetime.now().weekday())
        nav = ttk.Frame(marco); nav.pack(fill='x')
        ttk.Button(nav,text='◀',command=lambda:self.cambiar_semana(-1)).pack(side='left')
        ttk.Button(nav,text='Hoy',command=lambda:self.cambiar_semana(0)).pack(side='left')
        ttk.Button(nav,text='▶',command=lambda:self.cambiar_semana(1)).pack(side='right')
        self.periodo = ttk.Label(nav); self.periodo.pack(expand=True)
        self.dias = ttk.Frame(marco); self.dias.pack(fill='x',pady=6)
        self.agenda_listas = []
        self.agenda_fechas = []
        for i,nombre in enumerate(('Lun','Mar','Mié','Jue','Vie','Sáb','Dom')):
            self.dias.columnconfigure(i,weight=1,uniform='dia')
            dia = ttk.Frame(self.dias); dia.grid(row=0,column=i,sticky='nsew',padx=2)
            etiqueta=ttk.Label(dia,text=nombre,anchor='center'); etiqueta.pack(fill='x')
            self.agenda_fechas.append(etiqueta)
            lista=tk.Listbox(dia,height=8,width=9,font=(FUENTE,9),exportselection=False,relief='flat',highlightthickness=1,highlightbackground=COLOR_BORDE)
            lista.pack(fill='x'); lista.bind('<<ListboxSelect>>',lambda e,j=i:self.detalle_agenda(j))
            self.agenda_listas.append(lista)
        self.detalle_semana=ttk.Label(marco,text='Selecciona una cita para consultar sus datos.',wraplength=520)
        self.detalle_semana.pack(anchor='w',pady=4)
        ttk.Label(marco,text='Azul: programada  |  Verde: atendida  |  Rojo: cancelada').pack(anchor='w')
        self.foto_inicio=self.foto_citas.subsample(2,2)
        panel=ttk.Frame(zona,padding=6); panel.grid(row=0,column=1,sticky='n')
        ttk.Label(panel,image=self.foto_inicio).pack()
        self.decorar(self.tabs[1], grid=True)
        self.decorar(self.tabs[2], grid=True)
        self.reportes_tab = ttk.Frame(self.notebook.contenido, padding=18)
        self.notebook.add(self.reportes_tab, text='Archivos PDF')
        ttk.Label(self.reportes_tab, text='Archivos PDF', font=(FUENTE,18,'bold')).pack(anchor='w', pady=10)
        ttk.Label(self.reportes_tab, text='Seleccione un reporte y la ubicación donde desea guardarlo.').pack(anchor='w')
        opciones = ['Citas agendadas','Todas las citas','Pacientes','Médicos y turnos','Atenciones','Inventario','Recetas','Comprobante de cita','Historia clínica']
        if getattr(self,'rol','Administrador') == 'Administrador':
            opciones.insert(0,'Agenda semanal')
        ttk.Label(self.reportes_tab,text='Documentos clínicos').pack(anchor='w',pady=(12,3))
        seleccion = ttk.Combobox(self.reportes_tab,values=opciones,state='readonly',width=42)
        seleccion.pack(anchor='w'); seleccion.current(0)
        ttk.Button(self.reportes_tab,text='Exportar PDF',command=lambda:self.exportar_pdf(seleccion.get())).pack(anchor='w',pady=6)
        ttk.Label(self.reportes_tab,text='Para comprobantes e historias, seleccione antes la cita o paciente en Admisión.').pack(anchor='w')
        if getattr(self,'rol','Administrador') == 'Administrador':
            ttk.Label(self.reportes_tab,text='Documentos administrativos').pack(anchor='w',pady=(14,3))
            extra = ttk.Combobox(self.reportes_tab,values=('Usuarios','Roles y permisos','Servicios','Inventario','Movimientos','Seguimientos','Auditoría','Sesiones'),state='readonly',width=42)
            extra.pack(anchor='w'); extra.current(0)
            botones = ttk.Frame(self.reportes_tab); botones.pack(anchor='w',pady=6)
            for formato in ('PDF','Excel'):
                ttk.Button(botones,text='Exportar '+formato,command=lambda f=formato:self.exportar_extra(extra.get(),f)).pack(side='left',padx=3)
        self.decorar(self.reportes_tab)
        self.actualizar_panel()
        self.notebook.ordenar_menu()
        self.notebook.select(self.inicio_tab)

    def actualizar_panel(self):
        if not hasattr(self, 'indicadores'): return
        for w,n in zip(self.indicadores, (len(pacientes),len(medicos),sum(c.esta_programada() for c in citas),len(atenciones),len(inventario._medicamentos),len(recetas))):
            w.configure(text=str(n))
        self.actualizar_agenda()

    def decorar(self,padre,grid=False):
        panel=ttk.Frame(padre,padding=6)
        if grid: panel.grid(row=3,column=0,columnspan=2,sticky='n',pady=8)
        else: panel.pack(anchor='center',pady=8)
        ttk.Label(panel,image=self.foto_inicio).pack()

    def cambiar_semana(self,paso):
        hoy=datetime.now().date()
        self.semana = self.semana+timedelta(days=7*paso) if paso else hoy-timedelta(days=hoy.weekday())
        self.actualizar_agenda()

    def citas_semana(self):
        return sorted((c for c in citas if self.semana <= datetime.strptime(c._fecha,FORMATO_FECHA).date() < self.semana+timedelta(days=7)),key=lambda c:datetime.strptime(c._fecha+' '+c._hora,FORMATO_FECHA+' '+FORMATO_HORA))

    def actualizar_agenda(self):
        self.periodo.configure(text=f'{self.semana:%d/%m/%Y} – {self.semana+timedelta(days=6):%d/%m/%Y}')
        self.agenda_registros=[[] for _ in range(7)]
        for i,lista in enumerate(self.agenda_listas):
            lista.delete(0,'end')
            self.agenda_fechas[i].configure(text=f'{("Lun","Mar","Mié","Jue","Vie","Sáb","Dom")[i]} {(self.semana+timedelta(days=i)):%d/%m}')
        if getattr(self,'rol','Administrador')=='Administrador':
            for c in self.citas_semana():
                i=(datetime.strptime(c._fecha,FORMATO_FECHA).date()-self.semana).days
                lista=self.agenda_listas[i]; self.agenda_registros[i].append(c)
                lista.insert('end',c._hora+' '+c._codigo)
                lista.itemconfigure('end',bg={'Programada':'#d5e3ee','Atendida':'#d3e6d4','Cancelada':'#f1d5cf'}.get(c._estado,'white'))
        self.detalle_semana.configure(text='Selecciona una cita para consultar sus datos.' if getattr(self,'rol','Administrador')=='Administrador' else 'Agenda detallada reservada al administrador.')

    def detalle_agenda(self,i):
        seleccion=self.agenda_listas[i].curselection()
        if seleccion:
            c=self.agenda_registros[i][seleccion[0]]
            self.detalle_semana.configure(text=f'{c._codigo} | {c._paciente.get_nombre()} | {c._medico._nombre} | {c._fecha} {c._hora} | {c._estado}')

    def datos_reporte(self, nombre):
        if nombre == 'Agenda semanal':
            if getattr(self,'rol','Administrador')!='Administrador': raise ValueError('Sin permiso')
            return ['Código','Paciente','Médico','Fecha','Hora','Estado'], [(c._codigo,c._paciente.get_nombre(),c._medico._nombre,c._fecha,c._hora,c._estado) for c in self.citas_semana()]
        if nombre in ('Citas agendadas','Todas las citas','Comprobante de cita'):
            lista = citas
            if nombre == 'Citas agendadas': lista = [c for c in citas if c.esta_programada()]
            if nombre == 'Comprobante de cita': lista = [self.seleccionado(citas,'c_codigo')]
            return ['Código','Paciente','Médico','Fecha','Hora','Estado'], [(c._codigo,c._paciente.get_nombre(),c._medico._nombre,c._fecha,c._hora,c._estado) for c in lista]
        if nombre == 'Pacientes': return ['Código','Nombre','DNI protegido'], [(p.get_codigo(),p.get_nombre(),p.get_dni()) for p in pacientes]
        if nombre == 'Médicos y turnos': return ['Código','Nombre','Especialidad','Turnos'], [(m._codigo,m._nombre,m._especialidad,', '.join(m.consultar_disponibilidad())) for m in medicos]
        if nombre == 'Inventario': return ['Código','Medicamento','Stock'], [(m.get_codigo(),m.get_nombre(),m.get_stock()) for m in inventario._medicamentos]
        if nombre == 'Recetas': return ['Código','Atención','Medicamento','Cantidad'], [(r._codigo,r._atencion._codigo,r._medicamento.get_nombre(),r._cantidad) for r in recetas]
        lista = atenciones
        if nombre == 'Historia clínica':
            p = self.paciente_buscado()
            lista = [a for a in atenciones if a._cita._paciente is p]
        return ['Código','Paciente','DNI protegido','Cita','Tipo','Diagnóstico'], [(a._codigo,a._cita._paciente.get_nombre(),a._cita._paciente.get_dni(),a._cita._codigo,a._tipo,a._diagnostico) for a in lista]

    def exportar_pdf(self, nombre):
        try:
            columnas, filas = self.datos_reporte(nombre)
            ruta = filedialog.asksaveasfilename(parent=self.ventana, defaultextension='.pdf', filetypes=[('PDF','*.pdf')], initialfile=nombre.replace(' ','_')+'.pdf')
            if not ruta: return
            crear_pdf(ruta,nombre,columnas,filas)
            self.mostrar('PDF guardado: '+ruta)
        except (ValueError, OSError, ImportError) as e:
            messagebox.showwarning('Reporte PDF',str(e),parent=self.ventana)

    def estadisticas(self):
        return (f'Pacientes: {len(pacientes)} | Médicos: {len(medicos)} | Citas: {len(citas)} | '
                f'Atenciones: {len(atenciones)} | Recetas: {len(recetas)}')


# ---------------------------------------------------------------------------
# Inicio de la aplicación
# ---------------------------------------------------------------------------
def crear_pdf(ruta, titulo, columnas, filas):
    try:
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
    except ImportError:
        raise ImportError('Instala ReportLab: python -m pip install reportlab') from None
    doc = SimpleDocTemplate(str(ruta), pagesize=landscape(A4), leftMargin=36,rightMargin=36,topMargin=36,bottomMargin=36)
    estilos=getSampleStyleSheet()
    celda=ParagraphStyle('Celda',fontName='Helvetica',fontSize=9,leading=12,splitLongWords=True)
    cab=ParagraphStyle('Cabecera',parent=celda,textColor=colors.white,fontName='Helvetica-Bold')
    datos=[[Paragraph(escape(str(c)),cab) for c in columnas]]
    datos.extend([[Paragraph(escape(str(v)),celda) for v in fila] for fila in filas])
    if not filas: datos.append([Paragraph('Sin registros',celda)]+['']*(len(columnas)-1))
    tabla=Table(datos,colWidths=[doc.width/len(columnas)]*len(columnas),repeatRows=1)
    tabla.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor(COLOR_PRIMARIO)),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor(COLOR_FONDO)]),('VALIGN',(0,0),(-1,-1),'TOP'),('BOTTOMPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),7)]))
    def pie(canvas, doc):
        canvas.setFont('Helvetica',8)
        canvas.drawString(36,20,'SistemaRural-PE | Prototipo académico - datos ficticios')
        canvas.drawRightString(doc.pagesize[0]-36,20,f'Página {doc.page}')
    doc.build([Paragraph('SistemaRural-PE | Puesto de Salud Chontapaccha',estilos['Heading2']),Paragraph(escape(titulo),estilos['Title']),Paragraph(f'Generado: {datetime.now():%d/%m/%Y %H:%M} | Registros: {len(filas)}',estilos['Normal']),Spacer(1,14),tabla],onFirstPage=pie,onLaterPages=pie)

# Ampliación administrativa del sistema original.
ROLES = {'Administrador': {'Admisión','Consulta médica','Gestión interna','Inventario','Reportes','Usuarios','Roles y permisos','Servicios','Seguimientos','Auditoría','Sesiones','Copias de seguridad','Configuración'},
         'Recepcionista': {'Admisión','Servicios','Seguimientos','Configuración'},
         'Médico': {'Consulta médica','Seguimientos','Configuración'}}

def clave_usuario(password, sal):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), sal, 600000)

class BaseAmpliada(BaseDatos):
    def __init__(self, ruta):
        super().__init__(ruta)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS usuarios(nombre TEXT PRIMARY KEY, sal BLOB NOT NULL, hash BLOB NOT NULL, rol TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS auditoria(id INTEGER PRIMARY KEY, fecha TEXT, usuario TEXT, accion TEXT, resultado TEXT);
        CREATE TABLE IF NOT EXISTS sesiones(id INTEGER PRIMARY KEY, usuario TEXT, inicio TEXT, fin TEXT);
        CREATE TABLE IF NOT EXISTS servicios(nombre TEXT PRIMARY KEY, descripcion TEXT);
        CREATE TABLE IF NOT EXISTS seguimientos(id INTEGER PRIMARY KEY, paciente TEXT, fecha TEXT, nota TEXT, estado TEXT);
        CREATE TABLE IF NOT EXISTS movimientos(id INTEGER PRIMARY KEY, fecha TEXT, codigo TEXT, cambio INTEGER, motivo TEXT);
        """)
    def crear_usuario(self,nombre,password,rol):
        simple=lambda t: t.strip().casefold().replace('é','e')
        rol=next((r for r in ROLES if simple(r)==simple(rol)),rol)
        if not (3 <= len(nombre) <= 30 and nombre.isalpha()) or len(password)<8 or rol not in ROLES:
            raise ValueError('Usuario de 3 a 30 letras, sin números ni símbolos; contraseña de mínimo 8 caracteres')
        if self.buscar_usuario(nombre): raise ValueError('El usuario ya existe')
        sal=secrets.token_bytes(16)
        with self.db: self.db.execute('INSERT INTO usuarios VALUES(?,?,?,?)',(nombre,sal,clave_usuario(password,sal),rol))
    def buscar_usuario(self,nombre):
        filas=self.db.execute('SELECT nombre,sal,hash,rol FROM usuarios').fetchall()
        exacta=next((f for f in filas if f[0]==nombre),None)
        coincidencias=[f for f in filas if f[0].casefold()==nombre.casefold()]
        return exacta or (coincidencias[0] if len(coincidencias)==1 else None)
    def autenticar(self,nombre,password):
        fila=self.buscar_usuario(nombre)
        return fila[3] if fila and hmac.compare_digest(fila[2],clave_usuario(password,fila[1])) else None
    def auditar(self,usuario,accion,resultado):
        with self.db: self.db.execute('INSERT INTO auditoria(fecha,usuario,accion,resultado) VALUES(?,?,?,?)',(datetime.now().isoformat(timespec='seconds'),usuario,accion,resultado))

class SistemaCompleto(InterfazSistemaRural):
    def __init__(self,ventana,base,usuario,rol):
        self.rol=rol
        super().__init__(ventana,base,usuario)
        self.paginas_extra={}
        self.tablas_extra={}
        for nombre in ('Usuarios','Roles y permisos','Servicios','Inventario','Seguimientos','Auditoría','Sesiones','Copias de seguridad','Configuración'):
            if nombre in ROLES[rol]: self.crear_modulo(nombre)
        self.notebook.botones[3].configure(text='Inicio')
        self.notebook.botones[4].configure(text='Archivos PDF')
        for i,nombre in enumerate(('Admisión','Consulta médica','Gestión interna')):
            if nombre not in ROLES[rol]: self.notebook.botones[i].pack_forget()
        if 'Reportes' not in ROLES[rol]: self.notebook.botones[4].pack_forget()
        tk.Button(self.notebook.menu,text='Cerrar sesión',command=self.cerrar_sesion,bg=COLOR_MENU,fg='white',relief='flat').pack(side='bottom',fill='x',pady=4,before=self.notebook.botones[3])
        self.notebook.select(self.inicio_tab)
    def cerrar_sesion(self):
        if messagebox.askyesno('Confirmar cierre de sesión', '¿Estás seguro de que deseas cerrar sesión?', parent=self.ventana):
            self.ventana.quit()
    def _crear_pie(self):
        pie=ttk.Frame(self.ventana); pie.pack(fill='x')
        self.etiqueta_usuario=ttk.Label(pie,text=f'Usuario: {self.usuario} | {self.rol} | Solo datos ficticios'); self.etiqueta_usuario.pack(side='left')
        ttk.Button(pie,text='Limpiar campos',command=self.limpiar).pack(side='right')
    def ejecutar(self,accion,modifica=True):
        # Conserva las validaciones originales y registra el resultado sin datos clínicos.
        antes={m.get_codigo():m.get_stock() for m in inventario._medicamentos}
        super().ejecutar(accion,modifica)
        mensaje=self.resultado.get('1.0','end').strip()
        fallo=mensaje.startswith('ERROR:') or mensaje.startswith('Seleccione')
        cancelada=mensaje=='Operación cancelada'
        resultado='Revisar' if fallo else 'Cancelada' if cancelada else 'Ejecutada'
        self.base.auditar(self.usuario,accion.__name__,resultado)
        if modifica and not fallo:
            with self.base.db:
                ahora={m.get_codigo():m.get_stock() for m in inventario._medicamentos}
                for codigo in sorted(antes.keys()|ahora.keys()):  # Incluye eliminados
                    cambio=ahora.get(codigo,0)-antes.get(codigo,0)
                    if cambio: self.base.db.execute('INSERT INTO movimientos(fecha,codigo,cambio,motivo) VALUES(?,?,?,?)',(datetime.now().isoformat(timespec='seconds'),codigo,cambio,accion.__name__))
        self.refrescar_extras()
    def crear_modulo(self,nombre):
        pagina=ttk.Frame(self.notebook.contenido,padding=12); self.notebook.add(pagina,text=nombre); self.paginas_extra[nombre]=pagina
        ttk.Label(pagina,text=nombre,font=(FUENTE,18,'bold')).pack(anchor='w',pady=8)
        if nombre == 'Configuración':
            self.formulario_configuracion(pagina)
            return
        acciones={'Usuarios':[('Crear usuario',self.nuevo_usuario)],'Servicios':[('Registrar servicio',self.nuevo_servicio)],'Inventario':[('Entrada / salida',self.movimiento)],'Seguimientos':[('Registrar seguimiento',self.nuevo_seguimiento),('Completar seguimiento',self.completar)],'Copias de seguridad':[('Crear copia SQLite',self.copia)]}
        for texto,fn in acciones.get(nombre,[]): ttk.Button(pagina,text=texto,command=lambda f=fn:self.operacion(f)).pack(anchor='w',pady=3)
        if nombre in ('Copias de seguridad','Configuración'):
            self.decorar(pagina)
            return
        cols,filas=self.info_extra(nombre)
        tabla=ttk.Treeview(pagina,columns=tuple(range(len(cols))),show='headings',height=8)
        for i,c in enumerate(cols): tabla.heading(i,text=c); tabla.column(i,width=110,minwidth=55)
        tabla.pack(fill='both',expand=True); self.tablas_extra[nombre]=tabla
        ttk.Button(pagina,text='Actualizar',command=self.refrescar_extras).pack(anchor='w')
        self.refrescar_extras()
    def info_extra(self,n):
        consultas={'Usuarios':(['Usuario','Rol'],'SELECT nombre,rol FROM usuarios'),'Servicios':(['Servicio','Descripción'],'SELECT * FROM servicios'),'Seguimientos':(['ID','Paciente','Fecha','Nota','Estado'],'SELECT * FROM seguimientos'),'Auditoría':(['ID','Fecha','Usuario','Acción','Resultado'],'SELECT * FROM auditoria ORDER BY id DESC'),'Sesiones':(['ID','Usuario','Inicio','Fin'],'SELECT * FROM sesiones ORDER BY id DESC'),'Inventario':(['Código','Medicamento','Stock','Estado'],'SELECT codigo,nombre,stock,CASE WHEN stock=0 THEN \'Agotado\' WHEN stock<10 THEN \'Bajo\' ELSE \'Disponible\' END FROM medicamentos')}
        if n=='Roles y permisos': return ['Rol','Módulos'],[(r,', '.join(sorted(v))) for r,v in ROLES.items()]
        if n=='Movimientos': return ['ID','Fecha','Código','Cambio','Motivo'],self.base.db.execute('SELECT * FROM movimientos').fetchall()
        cols,sql=consultas[n]; return cols,self.base.db.execute(sql).fetchall()
    def refrescar_extras(self):
        for n,t in getattr(self,'tablas_extra',{}).items():
            t.delete(*t.get_children())
            for f in self.info_extra(n)[1]: t.insert('','end',values=f)
    def pedir(self,titulo,texto,**kw):
        v=simpledialog.askstring(titulo,texto,parent=self.ventana,**kw)
        if v is None: raise ValueError('Operación cancelada')
        return v.strip()
    def operacion(self,fn):
        try:
            fn(); self.base.auditar(self.usuario,fn.__name__,'Correcto'); self.refrescar_extras(); self.refrescar(); self.actualizar_panel()
        except (ValueError,sqlite3.Error,OSError) as e:
            self.base.cargar(); self.base.auditar(self.usuario,fn.__name__,'No completada'); messagebox.showwarning('Aviso',str(e),parent=self.ventana)
    def nuevo_usuario(self):
        n=self.pedir('Usuario','Nombre de acceso'); p=self.pedir('Usuario','Contraseña (mínimo 8 caracteres)',show='*'); r=self.pedir('Usuario','Administrador / Médico / Recepcionista'); self.base.crear_usuario(n,p,r)
    def nuevo_servicio(self):
        n=self.pedir('Servicio','Nombre'); d=self.pedir('Servicio','Descripción')
        if not 3<=len(n)<=60 or len(d)>200: raise ValueError('Longitud inválida')
        if self.base.db.execute('SELECT 1 FROM servicios WHERE nombre=?',(n,)).fetchone(): raise ValueError('El servicio ya existe')
        with self.base.db: self.base.db.execute('INSERT INTO servicios VALUES(?,?)',(n,d))
    def movimiento(self):
        t=self.tablas_extra['Inventario']; sel=t.selection()
        if not sel: raise ValueError('Seleccione un medicamento')
        codigo=t.item(sel[0],'values')[0]; m=buscar_por_codigo(inventario._medicamentos,codigo)
        texto=self.pedir('Inventario','Cantidad positiva para entrada, negativa para salida')
        if not re.fullmatch(r'-?[0-9]{1,6}',texto): raise ValueError('Escriba un número entero, por ejemplo 10 o -5')
        cantidad=int(texto); motivo=self.pedir('Inventario','Motivo')
        if not cantidad or not motivo or len(motivo)>120: raise ValueError('Movimiento inválido')
        m.set_stock(m.get_stock()+cantidad); self.base.guardar()
        with self.base.db: self.base.db.execute('INSERT INTO movimientos(fecha,codigo,cambio,motivo) VALUES(?,?,?,?)',(datetime.now().isoformat(timespec='seconds'),codigo,cantidad,motivo))
    def nuevo_seguimiento(self):
        codigo=self.pedir('Seguimiento','Código paciente'); buscar_por_codigo(pacientes,codigo)
        fecha=normalizar_fecha(self.pedir('Seguimiento','Fecha DD/MM/AAAA')); nota=self.pedir('Seguimiento','Nota (máximo 200 caracteres)')
        if not 1<=len(nota)<=200: raise ValueError('Nota inválida')
        with self.base.db: self.base.db.execute('INSERT INTO seguimientos(paciente,fecha,nota,estado) VALUES(?,?,?,?)',(codigo,fecha,nota,'Pendiente'))
    def completar(self):
        t=self.tablas_extra['Seguimientos']; sel=t.selection()
        if not sel: raise ValueError('Seleccione un seguimiento')
        with self.base.db: self.base.db.execute('UPDATE seguimientos SET estado=? WHERE id=?',('Completado',t.item(sel[0],'values')[0]))
    def copia(self):
        ruta=filedialog.asksaveasfilename(defaultextension='.db',filetypes=[('SQLite','*.db')],parent=self.ventana)
        if ruta:
            if Path(ruta).resolve()==Path(self.base.db.execute('PRAGMA database_list').fetchone()[2]).resolve(): raise ValueError('Seleccione otro archivo')
            destino=sqlite3.connect(ruta)
            try: self.base.db.backup(destino)
            finally: destino.close()
    def formulario_configuracion(self, pagina):
        ttk.Label(pagina,text='Administra tu cuenta y protege tu acceso.').pack(anchor='w',pady=(0,12))
        panel=tk.Frame(pagina,bg=COLOR_FONDO); panel.pack(fill='x',anchor='n')
        panel.columnconfigure(0,weight=1); panel.columnconfigure(1,weight=1)
        actual=tk.StringVar(master=pagina,value=self.usuario)
        def tarjeta(col,titulo,color):
            f=tk.Frame(panel,bg='white',padx=20,pady=18,highlightbackground=COLOR_BORDE,highlightthickness=1)
            f.grid(row=0,column=col,sticky='nsew',padx=6)
            tk.Label(f,text=titulo,bg='white',fg=color,font=(FUENTE,16,'bold')).pack(anchor='w',pady=(0,10))
            return f
        def campo(f,titulo,oculto=False,variable=None,readonly=False):
            tk.Label(f,text=titulo,bg='white',fg=COLOR_TEXTO).pack(anchor='w',pady=(8,3))
            e=ttk.Entry(f,show='*' if oculto else '',textvariable=variable,width=25)
            e.pack(fill='x'); e.configure(state='readonly' if readonly else 'normal'); return e
        a=tarjeta(0,'Editar usuario',COLOR_PRIMARIO)
        campo(a,'Usuario actual',variable=actual,readonly=True)
        nombre=campo(a,'Nuevo nombre de usuario')
        nombre.configure(validate='key',validatecommand=(pagina.register(lambda v: len(v)<=30 and (not v or v.isalpha())),'%P'))
        clave=campo(a,'Contraseña actual',True)
        b=tarjeta(1,'Cambiar contraseña',COLOR_MENU)
        anterior=campo(b,'Contraseña actual',True); nueva=campo(b,'Nueva contraseña (mínimo 8 caracteres)',True); confirma=campo(b,'Confirmar nueva contraseña',True)
        def guardar_usuario():
            try:
                n=nombre.get(); fila=self.base.buscar_usuario(self.usuario)
                if not fila or not self.base.autenticar(self.usuario,clave.get()): raise ValueError('Contraseña actual incorrecta')
                if not (3<=len(n)<=30 and n.isalpha()): raise ValueError('Ingrese de 3 a 30 letras')
                otro=self.base.buscar_usuario(n)
                if otro and otro[0]!=fila[0]: raise ValueError('El usuario ya existe')
                with self.base.db:
                    self.base.db.execute('UPDATE usuarios SET nombre=? WHERE nombre=?',(n,fila[0]))
                self.usuario=n; actual.set(n)
                self.etiqueta_usuario.configure(text=f'Usuario: {n} | {self.rol} | Solo datos ficticios')
                self.base.auditar(n,'Editar usuario','Correcto'); self.refrescar_extras()
                nombre.delete(0,'end'); clave.delete(0,'end')
                messagebox.showinfo('Configuración','Usuario actualizado',parent=self.ventana)
            except (ValueError,sqlite3.Error) as e: messagebox.showwarning('Configuración',str(e),parent=self.ventana)
        def guardar_clave():
            try:
                fila=self.base.buscar_usuario(self.usuario)
                if not fila or not self.base.autenticar(self.usuario,anterior.get()): raise ValueError('Contraseña actual incorrecta')
                p=nueva.get()
                if len(p)<8 or p!=confirma.get(): raise ValueError('Use mínimo 8 caracteres y confirme la contraseña')
                sal=secrets.token_bytes(16)
                with self.base.db: self.base.db.execute('UPDATE usuarios SET sal=?,hash=? WHERE nombre=?',(sal,clave_usuario(p,sal),fila[0]))
                self.base.auditar(self.usuario,'Cambiar contraseña','Correcto'); self.refrescar_extras()
                for e in (anterior,nueva,confirma): e.delete(0,'end')
                messagebox.showinfo('Configuración','Contraseña actualizada',parent=self.ventana)
            except (ValueError,sqlite3.Error) as e: messagebox.showwarning('Configuración',str(e),parent=self.ventana)
        visible=tk.BooleanVar(master=pagina,value=False)
        def mostrar():
            for e in (clave,anterior,nueva,confirma): e.configure(show='' if visible.get() else '*')
        ttk.Checkbutton(pagina,text='Mostrar contraseñas',variable=visible,command=mostrar).pack(anchor='w',pady=10)
        for f,t,c,fn in ((a,'Actualizar usuario',COLOR_PRIMARIO,guardar_usuario),(b,'Actualizar contraseña',COLOR_MENU,guardar_clave)):
            tk.Button(f,text=t,bg=c,fg='white',activebackground=c,activeforeground='white',relief='flat',pady=9,command=fn).pack(fill='x',pady=(16,0))

    def exportar_extra(self,n,e):
        try:
            cols,filas=self.info_extra(n); ext='.pdf' if e=='PDF' else '.xlsx'; ruta=filedialog.asksaveasfilename(defaultextension=ext,parent=self.ventana)
            if not ruta:return
            if e=='PDF': crear_pdf(ruta,n,cols,filas)
            else:
                from openpyxl import Workbook
                w=Workbook(); h=w.active; h.append(cols)
                for fila in filas:
                    h.append(["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v for v in fila])
                w.save(ruta)
            self.base.auditar(self.usuario,'Exportar '+n,'Correcto')
            messagebox.showinfo('Reporte','Archivo generado correctamente.',parent=self.ventana)
        except (ValueError,OSError,ImportError) as ex: messagebox.showwarning('Reporte',str(ex),parent=self.ventana)

def acceso_visual(raiz, base):
    """Formulario gráfico; conserva las cuentas existentes en SQLite."""
    w = tk.Toplevel(raiz)
    w.title('SistemaRural-PE | Acceso')
    ancho, alto = 960, 700
    w.geometry(f'{ancho}x{alto}+{max(0,(w.winfo_screenwidth()-ancho)//2)}+{max(0,(w.winfo_screenheight()-alto)//2)}')
    w.minsize(800, 650)
    w.configure(bg='white')
    resultado = []
    inicial = not base.db.execute('SELECT 1 FROM usuarios LIMIT 1').fetchone()
    lateral = tk.Frame(w, bg=COLOR_IMAGEN, width=320)
    lateral.pack(side='left', fill='both', expand=True)
    centro = tk.Frame(lateral, bg=COLOR_IMAGEN)
    centro.place(relx=.5, rely=.5, anchor='center')
    foto = tk.PhotoImage(data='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')
    imagen = tk.Label(centro, image=foto, bg=COLOR_IMAGEN, borderwidth=0)
    imagen.image = foto
    imagen.pack(pady=8)
    tk.Frame(centro, bg=COLOR_ACENTO, width=48, height=5).pack(pady=(8,6))
    for texto,tam in [('SistemaRural-PE',23),('Puesto de Salud Chontapaccha',12),('Cajamarca · Perú',11),('Grupo 6 | UPN',10)]:
        tk.Label(centro,text=texto,bg=COLOR_IMAGEN,fg=COLOR_TEXTO,font=(FUENTE,tam,'bold' if tam==23 else 'normal')).pack(pady=4)
    panel=tk.Frame(w,bg='white',padx=36,pady=25)
    panel.pack(side='right',fill='both',expand=True)
    tk.Label(panel,text='Crear cuenta' if inicial else 'Iniciar sesión',bg='white',fg=COLOR_TEXTO,font=(FUENTE,24,'bold')).pack(anchor='w',pady=(8,5))
    tk.Label(panel,text='Primera vez: crea tu usuario y contraseña' if inicial else 'Ingresa tus credenciales para continuar',bg='white',fg=COLOR_SUAVE,font=(FUENTE,11)).pack(anchor='w',pady=(0,18))
    usuario=tk.StringVar()
    password=tk.StringVar(); confirmar=tk.StringVar(); visible=tk.BooleanVar()
    def campo(titulo,var,oculto=False):
        tk.Label(panel,text=titulo,bg='white',fg=COLOR_TEXTO,font=(FUENTE,11,'bold')).pack(anchor='w')
        e=ttk.Entry(panel,textvariable=var,font=(FUENTE,12),show='*' if oculto else '')
        e.pack(fill='x',ipady=5,pady=(4,12)); return e
    u=campo('Usuario',usuario)
    if inicial:
        u.configure(validate='key', validatecommand=(w.register(lambda t: len(t)<=30 and (not t or t.isalpha())), '%P'))
    clave=campo('Contraseña (mínimo 8 caracteres)' if inicial else 'Contraseña',password,True)
    confirm=campo('Confirmar contraseña',confirmar,True) if inicial else None
    def mostrar():
        for e in (clave,confirm):
            if e is not None: e.configure(show='' if visible.get() else '*')
    tk.Checkbutton(panel,text='Mostrar contraseña',variable=visible,command=mostrar,bg='white',activebackground='white').pack(anchor='w')
    aviso=tk.Label(panel,text='',fg=COLOR_PELIGRO,bg='white',wraplength=310,justify='left'); aviso.pack(anchor='w',pady=5)
    def entrar(event=None):
        n=usuario.get().strip(); p=password.get()
        try:
            if inicial:
                if p!=confirmar.get(): raise ValueError('Las contraseñas no coinciden')
                base.crear_usuario(n,p,'Administrador')
            rol=base.autenticar(n,p)
            if not rol:
                base.auditar(n,'Inicio de sesión','Credenciales incorrectas')
                raise ValueError('Usuario o contraseña incorrectos. Si no tienes cuenta, pulsa Crear cuenta.')
            resultado.append((base.buscar_usuario(n)[0],rol)); w.destroy()
        except (ValueError,sqlite3.Error) as e:
            aviso.configure(text=str(e),fg=COLOR_PELIGRO); password.set(''); confirmar.set(''); clave.focus_set()
    tk.Button(panel,text='Crear cuenta e ingresar' if inicial else 'Iniciar sesión',command=entrar,bg=COLOR_PRIMARIO,fg='white',activebackground=COLOR_MENU,activeforeground='white',relief='flat',font=(FUENTE,12,'bold'),pady=8,cursor='hand2').pack(fill='x')
    def gestionar_cuenta(restablecer=False):
        try:
            if not inicial:
                admin=simpledialog.askstring('Autorización','Usuario administrador:',parent=w)
                if admin is None: return
                autorizacion=simpledialog.askstring('Autorización','Contraseña del administrador:',show='*',parent=w)
                if autorizacion is None: return
                if base.autenticar(admin.strip(),autorizacion)!='Administrador':
                    raise ValueError('Se requiere autorización de un administrador. No se modificó ninguna cuenta.')
            n=simpledialog.askstring('Cuenta','Nombre de usuario (solo letras):',initialvalue=usuario.get(),parent=w)
            if n is None: return
            n=n.strip()
            if not (3<=len(n)<=30 and n.isalpha()): raise ValueError('Usuario de 3 a 30 letras, sin números ni símbolos')
            fila=base.buscar_usuario(n)
            if restablecer and not fila: raise ValueError('El usuario no existe')
            if not restablecer and fila: raise ValueError('El usuario ya existe')
            p=simpledialog.askstring('Contraseña','Crea una contraseña de mínimo 8 caracteres:',show='*',parent=w)
            if p is None: return
            c=simpledialog.askstring('Contraseña','Confirma la contraseña:',show='*',parent=w)
            if c is None: return
            if len(p)<8 or p!=c: raise ValueError('Usa mínimo 8 caracteres y confirma la misma contraseña')
            if restablecer:
                sal=secrets.token_bytes(16)
                with base.db: base.db.execute('UPDATE usuarios SET sal=?,hash=? WHERE nombre=?',(sal,clave_usuario(p,sal),fila[0]))
                n=fila[0]
            else:
                rol='Administrador' if inicial else 'Recepcionista'
                if not inicial:
                    rol=simpledialog.askstring('Rol','Administrador / Médico / Recepcionista:',initialvalue=rol,parent=w)
                    if rol is None: return
                base.crear_usuario(n,p,rol)
            base.auditar(n,'Restablecer contraseña' if restablecer else 'Crear cuenta','Correcto')
            usuario.set(n); password.set(''); confirmar.set('')
            if inicial:
                resultado.append((n,'Administrador')); w.destroy(); return
            aviso.configure(text='Cuenta lista. Ingresa tu nueva contraseña.',fg=COLOR_PRIMARIO); clave.focus_set()
        except (ValueError,sqlite3.Error) as e:
            messagebox.showwarning('Cuenta',str(e),parent=w)
    ttk.Button(panel,text='Crear nueva cuenta',command=gestionar_cuenta).pack(fill='x',pady=(10,4))
    if not inicial:
        ttk.Button(panel,text='¿Olvidaste tu contraseña?',command=lambda:gestionar_cuenta(True)).pack(fill='x',pady=4)
    w.bind('<Return>',entrar); w.bind('<Escape>',lambda e:w.destroy())
    w.protocol('WM_DELETE_WINDOW',w.destroy)
    w.wait_visibility(); w.grab_set(); u.focus_set(); raiz.wait_window(w)
    return resultado[0] if resultado else None


def main():
    v=tk.Tk(); v.withdraw()
    aplicar_estilo(v)  # También da estilo a la pantalla de acceso
    base=None
    try:
        carpeta=Path.home()/'SistemaRural_PE_datos'; carpeta.mkdir(mode=0o700,exist_ok=True)
        base=BaseAmpliada(carpeta/ARCHIVO_BD); base.preparar_clave(); base.cargar()
        while True:
            acceso=acceso_visual(v,base)
            if acceso is None: break
            n,rol=acceso
            with base.db:
                sesion=base.db.execute('INSERT INTO sesiones(usuario,inicio) VALUES(?,?)',(n,datetime.now().isoformat(timespec='seconds'))).lastrowid
            try:
                app=SistemaCompleto(v,base,n,rol)
                v.protocol('WM_DELETE_WINDOW',app.cerrar_sesion)
                v.deiconify(); v.mainloop()
            finally:
                with base.db:
                    base.db.execute('UPDATE sesiones SET fin=? WHERE id=?',(datetime.now().isoformat(timespec='seconds'),sesion))
                v.withdraw()
                for widget in v.winfo_children(): widget.destroy()
    except (OSError,ValueError,sqlite3.Error) as e: messagebox.showerror('Sistema',str(e),parent=v)
    finally:
        if base is not None: base.db.close()
        v.destroy()

if __name__ == '__main__':
    main()
