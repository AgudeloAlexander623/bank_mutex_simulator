"""
Proyecto de sincronizacion con Mutex en un solo archivo.

Arquitectura interna:
1. Dominio: entidades y reglas del negocio.
2. Aplicacion: casos de uso de simulacion.
3. Infraestructura: implementaciones con y sin lock.
4. Presentacion: salida en consola.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import random
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, List, Protocol, Sequence

try:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk
except Exception:  # pragma: no cover - entorno sin Tk
    tk = None
    ttk = None
    scrolledtext = None
    messagebox = None


# ============================================================================
# DOMINIO
# ============================================================================


class TipoOperacion(str, Enum):
    """Representa los tipos de movimiento admitidos por la cuenta."""

    DEPOSITO = "deposito"
    RETIRO = "retiro"


@dataclass(frozen=True)
class OperacionPlanificada:
    """Define una operacion que un cliente intentara ejecutar."""

    cliente_id: int
    indice: int
    tipo: TipoOperacion
    monto_centavos: int


@dataclass(frozen=True)
class ResultadoOperacion:
    """Guarda el resultado de una operacion ejecutada por el banco."""

    cliente_id: int
    indice: int
    tipo: TipoOperacion
    monto_centavos: int
    saldo_anterior_centavos: int
    saldo_nuevo_centavos: int
    exitosa: bool


@dataclass
class CuentaBancaria:
    """Modela una cuenta bancaria simple basada en centavos."""

    titular: str
    saldo_centavos: int


@dataclass(frozen=True)
class ConfiguracionSimulacion:
    """Agrupa la configuracion necesaria para ejecutar la simulacion."""

    titular: str = "Cuenta Compartida"
    saldo_inicial_centavos: int = 100_000
    numero_clientes: int = 5
    operaciones_por_cliente: int = 8
    semilla: int = 42
    demora_operacion_segundos: float = 0.001
    demora_minima_cliente_segundos: float = 0.01
    demora_maxima_cliente_segundos: float = 0.03


@dataclass(frozen=True)
class ResumenEscenario:
    """Representa el resultado consolidado de un escenario."""

    nombre: str
    saldo_final_centavos: int
    saldo_esperado_centavos: int
    operaciones_exitosas: int
    operaciones_rechazadas: int
    duracion_segundos: float
    historial: Sequence[ResultadoOperacion]

    @property
    def diferencia_centavos(self) -> int:
        """Calcula la diferencia entre el saldo real y el esperado."""

        return self.saldo_final_centavos - self.saldo_esperado_centavos


class Banco(Protocol):
    """Contrato minimo para las implementaciones de banco."""

    def aplicar_operacion(self, operacion: OperacionPlanificada) -> ResultadoOperacion:
        """Ejecuta una operacion y retorna su resultado."""

    def obtener_saldo_centavos(self) -> int:
        """Retorna el saldo actual de la cuenta."""

    def obtener_historial(self) -> Sequence[ResultadoOperacion]:
        """Retorna las operaciones registradas."""


def formatear_moneda(centavos: int) -> str:
    """Convierte un valor entero en centavos a texto monetario legible."""

    signo = "-" if centavos < 0 else ""
    valor = abs(centavos) / 100
    return f"{signo}${valor:,.2f}"


def calcular_saldo_esperado(
    saldo_inicial_centavos: int,
    historial: Iterable[ResultadoOperacion],
) -> int:
    """Obtiene el saldo esperado usando solo operaciones exitosas."""

    saldo = saldo_inicial_centavos
    for operacion in historial:
        if not operacion.exitosa:
            continue
        if operacion.tipo is TipoOperacion.DEPOSITO:
            saldo += operacion.monto_centavos
        else:
            saldo -= operacion.monto_centavos
    return saldo


def calcular_saldo_esperado_desde_plan(
    saldo_inicial_centavos: int,
    plan_operaciones: Iterable[OperacionPlanificada],
) -> int:
    """
    Estima un maximo teorico sin validar retiros.

    Esta funcion es util solo para mostrar que el saldo esperado real debe
    calcularse desde las operaciones exitosas del historial final.
    """

    saldo = saldo_inicial_centavos
    for operacion in plan_operaciones:
        if operacion.tipo is TipoOperacion.DEPOSITO:
            saldo += operacion.monto_centavos
        else:
            saldo -= operacion.monto_centavos
    return saldo


# ============================================================================
# INFRAESTRUCTURA
# ============================================================================


class BancoBase:
    """Contiene comportamiento comun para las implementaciones de banco."""

    def __init__(self, titular: str, saldo_inicial_centavos: int, demora: float) -> None:
        """Crea la cuenta y prepara el historial de operaciones."""

        self._cuenta = CuentaBancaria(titular=titular, saldo_centavos=saldo_inicial_centavos)
        self._demora = demora
        self._historial: List[ResultadoOperacion] = []

    def obtener_saldo_centavos(self) -> int:
        """Retorna el saldo actual sin aplicar sincronizacion adicional."""

        return self._cuenta.saldo_centavos

    def obtener_historial(self) -> Sequence[ResultadoOperacion]:
        """Entrega una copia del historial para evitar mutaciones externas."""

        return list(self._historial)

    def _construir_resultado(
        self,
        operacion: OperacionPlanificada,
        saldo_anterior_centavos: int,
        saldo_nuevo_centavos: int,
        exitosa: bool,
    ) -> ResultadoOperacion:
        """Crea el objeto de salida de una operacion ejecutada."""

        return ResultadoOperacion(
            cliente_id=operacion.cliente_id,
            indice=operacion.indice,
            tipo=operacion.tipo,
            monto_centavos=operacion.monto_centavos,
            saldo_anterior_centavos=saldo_anterior_centavos,
            saldo_nuevo_centavos=saldo_nuevo_centavos,
            exitosa=exitosa,
        )

    def _aplicar(self, operacion: OperacionPlanificada) -> ResultadoOperacion:
        """Aplica una operacion sobre la cuenta compartida."""

        saldo_anterior = self._cuenta.saldo_centavos
        time.sleep(self._demora)

        if operacion.tipo is TipoOperacion.DEPOSITO:
            saldo_nuevo = saldo_anterior + operacion.monto_centavos
            self._cuenta.saldo_centavos = saldo_nuevo
            resultado = self._construir_resultado(operacion, saldo_anterior, saldo_nuevo, True)
            self._historial.append(resultado)
            return resultado

        if saldo_anterior < operacion.monto_centavos:
            resultado = self._construir_resultado(operacion, saldo_anterior, saldo_anterior, False)
            self._historial.append(resultado)
            return resultado

        saldo_nuevo = saldo_anterior - operacion.monto_centavos
        self._cuenta.saldo_centavos = saldo_nuevo
        resultado = self._construir_resultado(operacion, saldo_anterior, saldo_nuevo, True)
        self._historial.append(resultado)
        return resultado


class BancoSinProteccion(BancoBase):
    """Implementa un banco vulnerable a condiciones de carrera."""

    def aplicar_operacion(self, operacion: OperacionPlanificada) -> ResultadoOperacion:
        """Ejecuta la operacion sin exclusividad entre hilos."""

        return self._aplicar(operacion)


class BancoConProteccion(BancoBase):
    """Implementa un banco protegido por un mutex."""

    def __init__(self, titular: str, saldo_inicial_centavos: int, demora: float) -> None:
        """Crea el banco e inicializa su lock de sincronizacion."""

        super().__init__(titular, saldo_inicial_centavos, demora)
        self._lock = threading.Lock()

    def aplicar_operacion(self, operacion: OperacionPlanificada) -> ResultadoOperacion:
        """Ejecuta la operacion dentro de una seccion critica."""

        with self._lock:
            return self._aplicar(operacion)

    def obtener_saldo_centavos(self) -> int:
        """Lee el saldo de forma segura."""

        with self._lock:
            return self._cuenta.saldo_centavos

    def obtener_historial(self) -> Sequence[ResultadoOperacion]:
        """Entrega el historial de forma segura."""

        with self._lock:
            return list(self._historial)


# ============================================================================
# APLICACION
# ============================================================================


class GeneradorPlanOperaciones:
    """Construye un conjunto reproducible de operaciones para la simulacion."""

    def __init__(self, configuracion: ConfiguracionSimulacion) -> None:
        """Guarda la configuracion base y la semilla aleatoria."""

        self._configuracion = configuracion
        self._random = random.Random(configuracion.semilla)

    def crear_plan(self) -> List[OperacionPlanificada]:
        """Genera el plan de operaciones para todos los clientes."""

        plan: List[OperacionPlanificada] = []
        for cliente_id in range(1, self._configuracion.numero_clientes + 1):
            for indice in range(1, self._configuracion.operaciones_por_cliente + 1):
                tipo = self._random.choice([TipoOperacion.DEPOSITO, TipoOperacion.RETIRO])
                monto_centavos = self._random.randint(1_000, 10_000)
                plan.append(
                    OperacionPlanificada(
                        cliente_id=cliente_id,
                        indice=indice,
                        tipo=tipo,
                        monto_centavos=monto_centavos,
                    )
                )
        return plan


@dataclass
class RegistroConsola:
    """Acumula mensajes para mostrarlos ordenadamente al final."""

    lineas: List[str] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def agregar(self, mensaje: str) -> None:
        """Guarda una linea en memoria."""

        with self.lock:
            self.lineas.append(mensaje)

    def imprimir(self) -> None:
        """Vuelca las lineas registradas en la consola."""

        with self.lock:
            lineas = list(self.lineas)
        for linea in lineas:
            print(linea)


class EjecutorEscenario:
    """Ejecuta un escenario concurrente sobre una implementacion de banco."""

    def __init__(self, configuracion: ConfiguracionSimulacion) -> None:
        """Guarda la configuracion compartida por los escenarios."""

        self._configuracion = configuracion

    def ejecutar(
        self,
        nombre: str,
        banco: Banco,
        plan_operaciones: Sequence[OperacionPlanificada],
    ) -> ResumenEscenario:
        """Lanza los hilos, ejecuta el plan y resume el escenario."""

        operaciones_por_cliente: dict[int, List[OperacionPlanificada]] = {}
        for operacion in plan_operaciones:
            operaciones_por_cliente.setdefault(operacion.cliente_id, []).append(operacion)

        barrera = threading.Barrier(self._configuracion.numero_clientes)
        consola = RegistroConsola()
        hilos: List[threading.Thread] = []
        inicio = time.perf_counter()

        for cliente_id in range(1, self._configuracion.numero_clientes + 1):
            operaciones_cliente = operaciones_por_cliente.get(cliente_id, [])
            hilo = threading.Thread(
                target=self._ejecutar_cliente,
                args=(cliente_id, operaciones_cliente, banco, barrera, consola),
                name=f"cliente-{cliente_id}",
            )
            hilos.append(hilo)
            hilo.start()

        for hilo in hilos:
            hilo.join()

        duracion = time.perf_counter() - inicio
        historial = banco.obtener_historial()
        saldo_esperado = calcular_saldo_esperado(
            self._configuracion.saldo_inicial_centavos,
            historial,
        )
        resumen = ResumenEscenario(
            nombre=nombre,
            saldo_final_centavos=banco.obtener_saldo_centavos(),
            saldo_esperado_centavos=saldo_esperado,
            operaciones_exitosas=sum(1 for item in historial if item.exitosa),
            operaciones_rechazadas=sum(1 for item in historial if not item.exitosa),
            duracion_segundos=duracion,
            historial=historial,
        )

        print()
        print("=" * 88)
        print(nombre.upper().center(88))
        print("=" * 88)
        consola.imprimir()
        return resumen

    def _ejecutar_cliente(
        self,
        cliente_id: int,
        operaciones: Sequence[OperacionPlanificada],
        banco: Banco,
        barrera: threading.Barrier,
        consola: RegistroConsola,
    ) -> None:
        """Procesa todas las operaciones asignadas a un cliente."""

        randomizador = random.Random(self._configuracion.semilla + cliente_id)
        consola.agregar(f"[Cliente {cliente_id}] listo para iniciar.")
        barrera.wait()

        for operacion in operaciones:
            resultado = banco.aplicar_operacion(operacion)
            if resultado.exitosa:
                accion = "Deposito" if resultado.tipo is TipoOperacion.DEPOSITO else "Retiro"
                consola.agregar(
                    f"[Cliente {cliente_id}] {accion} de "
                    f"{formatear_moneda(resultado.monto_centavos)} | "
                    f"saldo: {formatear_moneda(resultado.saldo_nuevo_centavos)}"
                )
            else:
                consola.agregar(
                    f"[Cliente {cliente_id}] Retiro rechazado de "
                    f"{formatear_moneda(resultado.monto_centavos)} | "
                    f"saldo disponible: {formatear_moneda(resultado.saldo_anterior_centavos)}"
                )

            time.sleep(
                randomizador.uniform(
                    self._configuracion.demora_minima_cliente_segundos,
                    self._configuracion.demora_maxima_cliente_segundos,
                )
            )

        consola.agregar(f"[Cliente {cliente_id}] termino sus operaciones.")


class SimuladorBancario:
    """Coordina la ejecucion de ambos escenarios y su comparativa final."""

    def __init__(self, configuracion: ConfiguracionSimulacion) -> None:
        """Prepara el generador de plan y el ejecutor de escenarios."""

        self._configuracion = configuracion
        self._generador = GeneradorPlanOperaciones(configuracion)
        self._ejecutor = EjecutorEscenario(configuracion)

    def ejecutar(self) -> tuple[ResumenEscenario, ResumenEscenario, List[OperacionPlanificada]]:
        """Ejecuta los escenarios con el mismo plan de operaciones."""

        plan_operaciones = self._generador.crear_plan()
        escenario_sin = self._ejecutor.ejecutar(
            nombre="Escenario sin proteccion",
            banco=BancoSinProteccion(
                titular=self._configuracion.titular,
                saldo_inicial_centavos=self._configuracion.saldo_inicial_centavos,
                demora=self._configuracion.demora_operacion_segundos,
            ),
            plan_operaciones=plan_operaciones,
        )
        escenario_con = self._ejecutor.ejecutar(
            nombre="Escenario con mutex",
            banco=BancoConProteccion(
                titular=self._configuracion.titular,
                saldo_inicial_centavos=self._configuracion.saldo_inicial_centavos,
                demora=self._configuracion.demora_operacion_segundos,
            ),
            plan_operaciones=plan_operaciones,
        )
        return escenario_sin, escenario_con, plan_operaciones

    def mostrar_comparacion(
        self,
        escenario_sin: ResumenEscenario,
        escenario_con: ResumenEscenario,
        plan_operaciones: Sequence[OperacionPlanificada],
    ) -> None:
        """Imprime una tabla comparativa con conclusiones del experimento."""

        saldo_teorico_sin_validaciones = calcular_saldo_esperado_desde_plan(
            self._configuracion.saldo_inicial_centavos,
            plan_operaciones,
        )

        print()
        print("=" * 88)
        print("ANALISIS COMPARATIVO".center(88))
        print("=" * 88)
        print(
            f"{'Metrica':<34}"
            f"{'Sin proteccion':>18}"
            f"{'Con mutex':>18}"
        )
        print("-" * 88)
        print(
            f"{'Saldo final':<34}"
            f"{formatear_moneda(escenario_sin.saldo_final_centavos):>18}"
            f"{formatear_moneda(escenario_con.saldo_final_centavos):>18}"
        )
        print(
            f"{'Saldo esperado real':<34}"
            f"{formatear_moneda(escenario_sin.saldo_esperado_centavos):>18}"
            f"{formatear_moneda(escenario_con.saldo_esperado_centavos):>18}"
        )
        print(
            f"{'Diferencia':<34}"
            f"{formatear_moneda(escenario_sin.diferencia_centavos):>18}"
            f"{formatear_moneda(escenario_con.diferencia_centavos):>18}"
        )
        print(
            f"{'Operaciones exitosas':<34}"
            f"{escenario_sin.operaciones_exitosas:>18}"
            f"{escenario_con.operaciones_exitosas:>18}"
        )
        print(
            f"{'Operaciones rechazadas':<34}"
            f"{escenario_sin.operaciones_rechazadas:>18}"
            f"{escenario_con.operaciones_rechazadas:>18}"
        )
        print(
            f"{'Duracion (segundos)':<34}"
            f"{escenario_sin.duracion_segundos:>18.4f}"
            f"{escenario_con.duracion_segundos:>18.4f}"
        )
        print("-" * 88)
        print(
            "Saldo teorico si todos los retiros se aprobaran: "
            f"{formatear_moneda(saldo_teorico_sin_validaciones)}"
        )
        print()
        print("Conclusiones:")
        if escenario_sin.diferencia_centavos != 0:
            print(
                f"- Sin proteccion hay inconsistencia de "
                f"{formatear_moneda(escenario_sin.diferencia_centavos)} "
                "por condiciones de carrera."
            )
        else:
            print(
                "- Sin proteccion no aparecio una inconsistencia en esta corrida, "
                "pero sigue siendo un escenario inseguro."
            )
        if escenario_con.diferencia_centavos == 0:
            print("- Con mutex el saldo final coincide con el esperado.")
        else:
            print(
                f"- Con mutex hubo una diferencia inesperada de "
                f"{formatear_moneda(escenario_con.diferencia_centavos)}."
            )


# ============================================================================
# PRESENTACION
# ============================================================================


def imprimir_encabezado(configuracion: ConfiguracionSimulacion) -> None:
    """Muestra el encabezado y la configuracion principal del programa."""

    print()
    print("+" + "-" * 86 + "+")
    print("|" + "SIMULACION DE SINCRONIZACION Y EXCLUSION MUTUA".center(86) + "|")
    print("+" + "-" * 86 + "+")
    print(f"Titular: {configuracion.titular}")
    print(f"Saldo inicial: {formatear_moneda(configuracion.saldo_inicial_centavos)}")
    print(f"Clientes: {configuracion.numero_clientes}")
    print(f"Operaciones por cliente: {configuracion.operaciones_por_cliente}")
    print(
        "Total de operaciones planificadas: "
        f"{configuracion.numero_clientes * configuracion.operaciones_por_cliente}"
    )
    print(f"Semilla aleatoria: {configuracion.semilla}")


def construir_parser() -> argparse.ArgumentParser:
    """Crea el parser de argumentos para ejecutar el proyecto."""

    parser = argparse.ArgumentParser(
        description="Simulador de sincronizacion con y sin mutex.",
    )
    parser.add_argument(
        "--pausar-al-final",
        action="store_true",
        help="Mantiene la consola abierta hasta presionar Enter.",
    )
    parser.add_argument(
        "--consola",
        action="store_true",
        help="Ejecuta el proyecto en modo texto sin abrir la interfaz grafica.",
    )
    return parser


def esperar_cierre(mensaje: str = "Presiona Enter para cerrar...") -> None:
    """Mantiene la ventana abierta para que el usuario pueda leer la salida."""

    try:
        input(mensaje)
    except EOFError:
        pass


def ejecutar_aplicacion() -> None:
    """Ejecuta el flujo principal del programa."""

    configuracion = ConfiguracionSimulacion()
    imprimir_encabezado(configuracion)

    simulador = SimuladorBancario(configuracion)
    escenario_sin, escenario_con, plan_operaciones = simulador.ejecutar()
    simulador.mostrar_comparacion(escenario_sin, escenario_con, plan_operaciones)

    print()
    print("Ejecucion finalizada.")


def generar_reporte_simulacion(
    configuracion: ConfiguracionSimulacion | None = None,
) -> tuple[str, ResumenEscenario, ResumenEscenario]:
    """Ejecuta la simulacion y devuelve su salida textual junto a los resultados."""

    configuracion = configuracion or ConfiguracionSimulacion()
    simulador = SimuladorBancario(configuracion)
    buffer = io.StringIO()

    with contextlib.redirect_stdout(buffer):
        imprimir_encabezado(configuracion)
        escenario_sin, escenario_con, plan_operaciones = simulador.ejecutar()
        simulador.mostrar_comparacion(escenario_sin, escenario_con, plan_operaciones)
        print()
        print("Ejecucion finalizada.")

    return buffer.getvalue(), escenario_sin, escenario_con


class TarjetaMetrica(ttk.Frame):
    """Muestra una metrica principal en una tarjeta compacta y vistosa."""

    def __init__(
        self,
        master: tk.Misc,
        titulo: str,
        color_fondo: str,
        color_texto: str = "#ffffff",
    ) -> None:
        """Crea la tarjeta con su titulo y colores base."""

        super().__init__(master, style="Card.TFrame", padding=(18, 14))
        self.configure(style="Card.TFrame")

        self._fondo = color_fondo
        self._texto = color_texto

        contenedor = tk.Frame(self, bg=color_fondo, highlightthickness=0)
        contenedor.pack(fill="both", expand=True)

        self._titulo = tk.Label(
            contenedor,
            text=titulo,
            bg=color_fondo,
            fg="#e6f7ff",
            font=("Segoe UI", 10, "bold"),
        )
        self._titulo.pack(anchor="w")

        self._valor = tk.Label(
            contenedor,
            text="--",
            bg=color_fondo,
            fg=color_texto,
            font=("Segoe UI", 20, "bold"),
        )
        self._valor.pack(anchor="w", pady=(8, 0))

        self._detalle = tk.Label(
            contenedor,
            text="Esperando simulacion",
            bg=color_fondo,
            fg="#d8f3ff",
            font=("Segoe UI", 9),
        )
        self._detalle.pack(anchor="w", pady=(4, 0))

    def actualizar(self, valor: str, detalle: str) -> None:
        """Actualiza el texto visible en la tarjeta."""

        self._valor.config(text=valor)
        self._detalle.config(text=detalle)


class InterfazSimuladorMutex:
    """Construye una interfaz grafica simple para ejecutar la simulacion."""

    def __init__(self, configuracion: ConfiguracionSimulacion | None = None) -> None:
        """Inicializa la ventana y todos los componentes visuales."""

        if tk is None or ttk is None or scrolledtext is None:
            raise RuntimeError("Tkinter no esta disponible en este entorno.")

        self._configuracion = configuracion or ConfiguracionSimulacion()
        self._hilo_ejecucion: threading.Thread | None = None

        self.raiz = tk.Tk()
        self.raiz.title("Mutex Sync Visual")
        self.raiz.geometry("1180x760")
        self.raiz.minsize(980, 680)
        self.raiz.configure(bg="#081229")

        self._definir_estilos()
        self._construir_interfaz()

    def _definir_estilos(self) -> None:
        """Configura los estilos base de ttk usados en la interfaz."""

        estilo = ttk.Style()
        try:
            estilo.theme_use("clam")
        except tk.TclError:
            pass

        estilo.configure("Root.TFrame", background="#081229")
        estilo.configure("Panel.TFrame", background="#0f1b3d")
        estilo.configure("Card.TFrame", background="#0f1b3d")
        estilo.configure("Accent.TButton", font=("Segoe UI", 11, "bold"), padding=10)
        estilo.map(
            "Accent.TButton",
            background=[("active", "#ffb703"), ("!disabled", "#ffd60a")],
            foreground=[("!disabled", "#102040")],
        )

    def _construir_interfaz(self) -> None:
        """Crea la distribucion principal y los widgets visibles."""

        contenedor = ttk.Frame(self.raiz, style="Root.TFrame", padding=18)
        contenedor.pack(fill="both", expand=True)
        contenedor.columnconfigure(0, weight=1)
        contenedor.rowconfigure(2, weight=1)

        encabezado = tk.Frame(contenedor, bg="#081229", highlightthickness=0)
        encabezado.grid(row=0, column=0, sticky="ew", pady=(0, 18))
        encabezado.columnconfigure(0, weight=1)
        encabezado.columnconfigure(1, weight=0)

        titulo = tk.Label(
            encabezado,
            text="Simulador de Mutex y Condiciones de Carrera",
            bg="#081229",
            fg="#f8fafc",
            font=("Segoe UI", 24, "bold"),
        )
        titulo.grid(row=0, column=0, sticky="w")

        subtitulo = tk.Label(
            encabezado,
            text="Una vista breve, clara y colorida para comparar un banco inseguro vs uno protegido.",
            bg="#081229",
            fg="#9bd1ff",
            font=("Segoe UI", 11),
        )
        subtitulo.grid(row=1, column=0, sticky="w", pady=(6, 0))

        self._boton_ejecutar = ttk.Button(
            encabezado,
            text="Ejecutar simulacion",
            command=self._iniciar_simulacion,
            style="Accent.TButton",
        )
        self._boton_ejecutar.grid(row=0, column=1, rowspan=2, sticky="e", padx=(18, 0))

        panel_resumen = tk.Frame(contenedor, bg="#081229", highlightthickness=0)
        panel_resumen.grid(row=1, column=0, sticky="ew", pady=(0, 18))
        for indice in range(4):
            panel_resumen.columnconfigure(indice, weight=1)

        self._tarjeta_sin = TarjetaMetrica(panel_resumen, "Saldo sin proteccion", "#ff006e")
        self._tarjeta_sin.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        self._tarjeta_con = TarjetaMetrica(panel_resumen, "Saldo con mutex", "#00b4d8")
        self._tarjeta_con.grid(row=0, column=1, sticky="nsew", padx=8)

        self._tarjeta_error = TarjetaMetrica(panel_resumen, "Error detectado", "#fb5607")
        self._tarjeta_error.grid(row=0, column=2, sticky="nsew", padx=8)

        self._tarjeta_tiempo = TarjetaMetrica(panel_resumen, "Duracion total", "#8338ec")
        self._tarjeta_tiempo.grid(row=0, column=3, sticky="nsew", padx=(8, 0))

        panel_detalle = tk.Frame(
            contenedor,
            bg="#0f1b3d",
            highlightbackground="#1d3557",
            highlightthickness=1,
            bd=0,
        )
        panel_detalle.grid(row=2, column=0, sticky="nsew")
        panel_detalle.columnconfigure(0, weight=1)
        panel_detalle.rowconfigure(1, weight=1)

        cabecera_detalle = tk.Frame(panel_detalle, bg="#0f1b3d")
        cabecera_detalle.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 10))
        cabecera_detalle.columnconfigure(0, weight=1)

        etiqueta_detalle = tk.Label(
            cabecera_detalle,
            text="Reporte completo",
            bg="#0f1b3d",
            fg="#ffffff",
            font=("Segoe UI", 14, "bold"),
        )
        etiqueta_detalle.grid(row=0, column=0, sticky="w")

        self._estado = tk.Label(
            cabecera_detalle,
            text="Listo para ejecutar.",
            bg="#0f1b3d",
            fg="#8ecae6",
            font=("Segoe UI", 10, "bold"),
        )
        self._estado.grid(row=0, column=1, sticky="e")

        self._salida = scrolledtext.ScrolledText(
            panel_detalle,
            wrap="word",
            bg="#06101f",
            fg="#dff6ff",
            insertbackground="#ffffff",
            relief="flat",
            borderwidth=0,
            font=("Consolas", 10),
            padx=16,
            pady=16,
        )
        self._salida.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 18))
        self._salida.insert(
            "1.0",
            "Presiona 'Ejecutar simulacion' para ver el comportamiento del sistema.\n",
        )
        self._salida.config(state="disabled")

        self._actualizar_tarjetas_iniciales()

    def _actualizar_tarjetas_iniciales(self) -> None:
        """Carga textos iniciales antes de ejecutar la simulacion."""

        self._tarjeta_sin.actualizar("--", "Banco vulnerable")
        self._tarjeta_con.actualizar("--", "Banco protegido")
        self._tarjeta_error.actualizar("--", "Condiciones de carrera")
        self._tarjeta_tiempo.actualizar("--", "Tiempo de respuesta")

    def _iniciar_simulacion(self) -> None:
        """Lanza la simulacion en segundo plano para no congelar la UI."""

        if self._hilo_ejecucion and self._hilo_ejecucion.is_alive():
            return

        self._boton_ejecutar.config(state="disabled")
        self._estado.config(text="Ejecutando simulacion...", fg="#ffd166")
        self._escribir_salida("Ejecutando simulacion, por favor espera...\n")

        self._hilo_ejecucion = threading.Thread(
            target=self._ejecutar_en_segundo_plano,
            daemon=True,
        )
        self._hilo_ejecucion.start()

    def _ejecutar_en_segundo_plano(self) -> None:
        """Corre la simulacion y agenda la actualizacion de la interfaz."""

        try:
            reporte, escenario_sin, escenario_con = generar_reporte_simulacion(self._configuracion)
            self.raiz.after(
                0,
                lambda: self._mostrar_resultados(reporte, escenario_sin, escenario_con),
            )
        except Exception as error:
            detalle = "".join(traceback.format_exception(type(error), error, error.__traceback__))
            self.raiz.after(0, lambda: self._mostrar_error(detalle))

    def _mostrar_resultados(
        self,
        reporte: str,
        escenario_sin: ResumenEscenario,
        escenario_con: ResumenEscenario,
    ) -> None:
        """Actualiza la GUI con el resultado de la simulacion."""

        self._escribir_salida(reporte)
        self._estado.config(text="Simulacion completada.", fg="#7df9ff")
        self._boton_ejecutar.config(state="normal")

        self._tarjeta_sin.actualizar(
            formatear_moneda(escenario_sin.saldo_final_centavos),
            "Resultado sin exclusividad",
        )
        self._tarjeta_con.actualizar(
            formatear_moneda(escenario_con.saldo_final_centavos),
            "Resultado protegido por lock",
        )
        self._tarjeta_error.actualizar(
            formatear_moneda(escenario_sin.diferencia_centavos),
            "Diferencia detectada en banco inseguro",
        )
        self._tarjeta_tiempo.actualizar(
            f"{escenario_con.duracion_segundos:.3f}s",
            "Tiempo del escenario con mutex",
        )

    def _mostrar_error(self, detalle: str) -> None:
        """Presenta el error en la interfaz y restaura el boton."""

        self._boton_ejecutar.config(state="normal")
        self._estado.config(text="Ocurrio un error.", fg="#ff8fab")
        self._escribir_salida(detalle)
        if messagebox is not None:
            messagebox.showerror("Error de ejecucion", "La simulacion produjo un error.")

    def _escribir_salida(self, contenido: str) -> None:
        """Reemplaza el contenido del panel de salida."""

        self._salida.config(state="normal")
        self._salida.delete("1.0", "end")
        self._salida.insert("1.0", contenido)
        self._salida.see("1.0")
        self._salida.config(state="disabled")

    def ejecutar(self) -> None:
        """Inicia el ciclo principal de la interfaz grafica."""

        self.raiz.mainloop()


def ejecutar_interfaz() -> None:
    """Inicia la interfaz grafica principal del proyecto."""

    try:
        interfaz = InterfazSimuladorMutex()
    except Exception as error:
        raise RuntimeError("No fue posible iniciar la interfaz grafica.") from error
    interfaz.ejecutar()


def main() -> int:
    """Punto de entrada del proyecto con manejo de errores visible."""

    parser = construir_parser()
    argumentos = parser.parse_args()

    try:
        if argumentos.consola:
            ejecutar_aplicacion()
        else:
            try:
                ejecutar_interfaz()
            except RuntimeError:
                print("No fue posible abrir la interfaz grafica. Se ejecutara en modo consola.\n")
                ejecutar_aplicacion()
        if argumentos.pausar_al_final:
            print()
            esperar_cierre()
        return 0
    except KeyboardInterrupt:
        print("\nEjecucion cancelada por el usuario.")
        if argumentos.pausar_al_final:
            print()
            esperar_cierre()
        return 130
    except Exception:
        print("\nSe produjo un error durante la ejecucion:\n")
        traceback.print_exc()
        print()
        esperar_cierre("Presiona Enter para cerrar despues de revisar el error...")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
