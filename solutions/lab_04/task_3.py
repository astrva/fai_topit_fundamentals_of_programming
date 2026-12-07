import tracemalloc
from collections import deque
from collections.abc import Iterable, Iterator


def read_measurements(lines: Iterable[str]) -> Iterator[float]:
    """Преобразует непустые строки в вещественные числа."""
    for line in lines:
        if line.strip():
            yield float(line)


def filter_range(values: Iterable[float], minimum: float, maximum: float) -> Iterator[float]:
    """Пропускает только значения из закрытого диапазона."""
    for value in values:
        if minimum <= value <= maximum:
            yield value


def moving_average(values: Iterable[float], window_size: int) -> Iterator[float]:
    """Выдает скользящее среднее для заданного размера окна."""
    if window_size <= 0:
        raise ValueError("размер окна должен быть положительным целым числом")
    window: deque[float] = deque(maxlen=window_size)
    for value in values:
        window.append(value)
        if len(window) == window_size:
            yield sum(window) / window_size


def build_pipeline(lines: Iterable[str]) -> Iterator[float]:
    """Конвейер: строки -> числа -> фильтрация диапазона -> скользящее среднее."""
    yield from moving_average(filter_range(read_measurements(lines), 10.0, 20.0), 2)


def take(n: int, iterable: Iterable) -> Iterator:
    """Выдает не более n первых элементов источника."""
    if n < 0:
        raise ValueError("n не может быть отрицательным")
    iterator = iter(iterable)
    for _ in range(n):
        try:
            yield next(iterator)
        except StopIteration:
            return


def drop(n: int, iterable: Iterable) -> Iterator:
    """Пропускает n первых элементов и выдает остальные."""
    if n < 0:
        raise ValueError("n не может быть отрицательным")
    iterator = iter(iterable)
    for _ in range(n):
        try:
            next(iterator)
        except StopIteration:
            return
    yield from iterator


def batch(iterable: Iterable, size: int) -> Iterator[list]:
    """Группирует элементы в пакеты заданного размера."""
    if size <= 0:
        raise ValueError("размер пакета должен быть положительным")
    iterator = iter(iterable)
    while True:
        chunk = list(take(size, iterator))
        if not chunk:
            return
        yield chunk


if __name__ == "__main__":
    raw_lines = ["10.0", "", "12.5", "100.0", "11.5", "13.0", "9.5"]

    pipeline = build_pipeline(raw_lines)
    print("первые два через next():", next(pipeline), next(pipeline))
    print("остальные значения:", list(pipeline))
    print("повторный обход исчерпанного генератора:", list(pipeline))
    print("новый конвейер:", list(build_pipeline(raw_lines)))

    try:
        list(moving_average([1.0, 2.0], 0))
    except ValueError as error:
        print("некорректное окно:", error)

    print("квадраты четных 1..20:", [n ** 2 for n in range(1, 21) if n % 2 == 0])
    print("длины непустых строк:", {len(line) for line in raw_lines if line})
    print("число: квадрат:", {n: n ** 2 for n in range(1, 11)})
    print("сумма квадратов большого диапазона:", sum(n ** 2 for n in range(1_000_000)))

    print("take(2):", list(take(2, filter_range(read_measurements(raw_lines), 10.0, 20.0))))
    print("drop(2):", list(drop(2, filter_range(read_measurements(raw_lines), 10.0, 20.0))))
    print("batch(2):", list(batch(filter_range(read_measurements(raw_lines), 10.0, 20.0), 2)))
    print("batch над конвейером:", list(batch(build_pipeline(raw_lines), 2)))

    source_lines = [str(float(number)) for number in range(100_000)]

    tracemalloc.start()
    lazy_total = sum(moving_average(filter_range(read_measurements(source_lines), 0.0, 100_000.0), 3))
    lazy_current, lazy_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    tracemalloc.start()
    numbers = [float(line) for line in source_lines if line.strip()]
    filtered = [value for value in numbers if 0.0 <= value <= 100_000.0]
    averaged = [sum(filtered[i:i + 3]) / 3 for i in range(len(filtered) - 2)]
    eager_total = sum(averaged)
    eager_current, eager_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    print(f"ленивый: текущий {lazy_current / 1024:.1f} КБ, пик {lazy_peak / 1024:.1f} КБ")
    print(f"списочный: текущий {eager_current / 1024:.1f} КБ, пик {eager_peak / 1024:.1f} КБ")
    print(f"отношение пиков: {eager_peak / lazy_peak:.0f}")
