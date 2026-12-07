from collections.abc import Iterable, Iterator

from task_2 import StepRange


def consume(iterable: Iterable) -> list:
    """Собирает элементы iterable, вручную используя iter() и next()."""
    iterator = iter(iterable)
    result = []
    while True:
        try:
            item = next(iterator)
        except StopIteration:
            break
        result.append(item)
    return result


def my_enumerate(iterable: Iterable, start: int = 0) -> Iterator[tuple]:
    """Упрощенный аналог enumerate(): пары (индекс, элемент)."""
    index = start
    for item in iterable:
        yield index, item
        index += 1


def my_zip(first: Iterable, second: Iterable) -> Iterator[tuple]:
    """Упрощенный аналог zip(): пары до конца самого короткого источника."""
    first_iterator = iter(first)
    second_iterator = iter(second)
    while True:
        try:
            left = next(first_iterator)
            right = next(second_iterator)
        except StopIteration:
            return
        yield left, right


if __name__ == "__main__":
    values = [10, 20, 30]
    iterator = iter(values)
    print("iterator is values:", iterator is values)
    print("iter(iterator) is iterator:", iter(iterator) is iterator)
    print(next(iterator))
    print(next(iterator))
    print(next(iterator))
    # print(next(iterator))  # StopIteration: итератор исчерпан (зафиксировано, строка закомментирована)

    print("consume список:", consume([10, 20, 30]))
    print("consume кортеж:", consume((1, 2, 3)))
    print("consume строка:", consume("abc"))
    print("consume range:", consume(range(4)))
    partial = iter([10, 20, 30])
    next(partial)
    print("consume частично использованный итератор:", consume(partial))

    print("повторный обход списка:", consume(values), consume(values))
    spent = iter(values)
    print("повторный обход итератора:", consume(spent), consume(spent))

    print("my_enumerate список:", list(my_enumerate(["a", "b"], start=1)))
    print("my_enumerate строка:", list(my_enumerate("abc")))
    print("my_enumerate генератор:", list(my_enumerate(x * x for x in range(3))))
    print("my_enumerate StepRange:", list(my_enumerate(StepRange(2, 11, 3))))
    print("my_zip списки:", list(my_zip([1, 2, 3], ["a", "b"])))
    print("my_zip строки:", list(my_zip("abc", "xy")))
    print("my_zip генераторы:", list(my_zip((x for x in range(3)), (x * 10 for x in range(5)))))
    print("my_zip StepRange:", list(my_zip(StepRange(0, 5, 1), StepRange(5, 0, -1))))
