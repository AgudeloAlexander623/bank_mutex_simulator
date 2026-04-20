# Simulador de sincronización con Mutex

Este proyecto implementa una simulación de concurrencia sobre una cuenta bancaria compartida para mostrar la diferencia entre trabajar **sin protección** y hacerlo **con exclusión mutua (`mutex`)**.

## Qué se hizo en el proyecto

- Se modeló una cuenta bancaria compartida con operaciones de **depósito** y **retiro**.
- Se generó un plan reproducible de operaciones concurrentes para varios clientes usando hilos.
- Se implementaron dos escenarios:
  - `BancoSinProteccion`: ejecuta operaciones sin control de concurrencia y puede producir condiciones de carrera.
  - `BancoConProteccion`: usa `threading.Lock` para proteger la sección crítica.
- Se registró el historial de operaciones, el saldo final, el saldo esperado y la diferencia entre ambos escenarios.
- Se añadió una comparación final que evidencia cómo el uso de `mutex` mantiene la consistencia del saldo.
- Se incluyó una **interfaz gráfica con Tkinter** y un **modo consola** para ejecutar la simulación.

## Estructura general

El archivo `main.py` organiza la solución en cuatro partes:

- **Dominio**: entidades, tipos de operación y configuración.
- **Aplicación**: generación del plan y ejecución de escenarios concurrentes.
- **Infraestructura**: bancos con y sin protección.
- **Presentación**: salida por consola e interfaz gráfica.

## Cómo ejecutar

Modo gráfico:

```bash
python3 main.py
```

Modo consola:

```bash
python3 main.py --consola
```

Opcionalmente se puede mantener la ventana abierta al final con:

```bash
python3 main.py --consola --pausar-al-final
```

## Resultado esperado

Al ejecutar el proyecto, ambos escenarios usan el mismo conjunto de operaciones. La diferencia es que:

- **Sin protección** pueden aparecer inconsistencias en el saldo final por condiciones de carrera.
- **Con mutex** el saldo final debe coincidir con el saldo esperado calculado a partir del historial de operaciones exitosas.
