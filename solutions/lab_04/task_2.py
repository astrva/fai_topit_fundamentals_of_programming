import time


class StepRangeIterator:
    """Итератор StepRange: хранит текущее значение, границу и шаг."""

    def __init__(self, start: int, stop: int, step: int) -> None:
        self.current = start
        self.stop = stop
        self.step = step

    def __iter__(self) -> "StepRangeIterator":
        """Итератор возвращает сам себя."""
        return self

    def __next__(self) -> int:
        """Возвращает очередное значение или возбуждает StopIteration."""
        if self.step > 0 and self.current >= self.stop:
            raise StopIteration
        if self.step < 0 and self.current <= self.stop:
            raise StopIteration
        value = self.current
        self.current += self.step
        return value


class StepRange:
    """Итерируемая последовательность целых чисел без хранения элементов."""

    def __init__(self, start: int, stop: int, step: int) -> None:
        if step == 0:
            raise ValueError("шаг StepRange не может быть нулевым")
        self.start = start
        self.stop = stop
        self.step = step

    def __iter__(self) -> StepRangeIterator:
        """Каждый обход создает новый независимый итератор."""
        return StepRangeIterator(self.start, self.stop, self.step)

    def __len__(self) -> int:
        """Число элементов вычисляется арифметически."""
        distance = (self.stop - self.start) * (1 if self.step > 0 else -1)
        if distance <= 0:
            return 0
        return (distance - 1) // abs(self.step) + 1

    def __contains__(self, value: object) -> bool:
        """Принадлежность проверяется вычислением, без перебора."""
        if not isinstance(value, int):
            return False
        steps, remainder = divmod(value - self.start, self.step)
        return remainder == 0 and 0 <= steps < len(self)

    def __repr__(self) -> str:
        return f"StepRange({self.start}, {self.stop}, {self.step})"


if __name__ == "__main__":
    numbers = StepRange(2, 11, 3)
    print("пример:", list(numbers))
    print("list(StepRange(0, 5, 1)):", list(StepRange(0, 5, 1)))
    print("list(StepRange(5, 0, -1)):", list(StepRange(5, 0, -1)))
    print("list(StepRange(0, 0, 1)):", list(StepRange(0, 0, 1)))
    print("list(StepRange(0, 5, -1)):", list(StepRange(0, 5, -1)))

    try:
        StepRange(0, 5, 0)
    except ValueError as error:
        print("нулевой шаг:", error)

    print("повторный обход:", list(numbers), list(numbers))
    print("len:", len(numbers), "repr:", repr(numbers))
    print("принадлежность 5, 4, 11:", 5 in numbers, 4 in numbers, 11 in numbers)

    first_iterator = iter(numbers)
    second_iterator = iter(numbers)
    print("поочередные next():")
    for turn in range(4):
        try:
            first_value = next(first_iterator)
        except StopIteration:
            first_value = "StopIteration"
        print(f"первый выдал {first_value}; current: {first_iterator.current} и {second_iterator.current}")
        try:
            second_value = next(second_iterator)
        except StopIteration:
            second_value = "StopIteration"
        print(f"второй выдал {second_value}; current: {first_iterator.current} и {second_iterator.current}")

    big = StepRange(0, 1_000_000, 1)
    target = 999_999

    start_time = time.perf_counter()
    found = target in big
    contains_time = time.perf_counter() - start_time

    start_time = time.perf_counter()
    comparisons = 0
    found_by_scan = False
    for value in big:
        comparisons += 1
        if value == target:
            found_by_scan = True
            break
    scan_time = time.perf_counter() - start_time

    print("__contains__:", found, f"{contains_time:.6f} с")
    print("обход:", found_by_scan, comparisons, "сравнений,", f"{scan_time:.6f} с")
