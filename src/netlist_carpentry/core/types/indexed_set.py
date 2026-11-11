from collections.abc import MutableSequence, MutableSet
from typing import Callable, Generic, Iterable, Iterator, List, Optional, Set, TypeVar, Union, overload

from typing_extensions import TypeAlias

T = TypeVar('T')
Slice: TypeAlias = 'slice[Optional[int], Optional[int], Optional[int]]'


class IndexedSet(MutableSet[T], MutableSequence[T], Generic[T]):
    def __init__(self, iterable: Optional[Iterable[T]] = None) -> None:
        self._set: Set[T] = set()
        self._list: List[T] = []
        if iterable is not None:
            self.extend(iterable)

    def __contains__(self, item: object) -> bool:
        return item in self._set

    def __iter__(self) -> Iterator[T]:
        return iter(self._list)

    def __len__(self) -> int:
        return len(self._list)

    def add(self, item: T) -> None:
        if item not in self._set:
            self._set.add(item)
            self._list.append(item)

    def discard(self, item: T) -> None:
        if item in self._set:
            self._set.remove(item)
            self._list.remove(item)

    def insert(self, index: int, item: T) -> None:
        if item not in self._set:
            self._set.add(item)
            self._list.insert(index, item)
        else:
            raise ValueError(f'Item {item!r} already present!')

    @overload
    def __getitem__(self, index: int) -> T: ...
    @overload
    def __getitem__(self, index: Slice) -> 'IndexedSet[T]': ...

    def __getitem__(self, index: Union[int, Slice]) -> Union[T, 'IndexedSet[T]']:
        if isinstance(index, slice):  # type: ignore[misc]
            return self.__class__(self._list[index])
        return self._list[index]

    @overload
    def __setitem__(self, index: int, item: T) -> None: ...
    @overload
    def __setitem__(self, index: Slice, item: Iterable[T]) -> None: ...

    def __setitem__(self, index: Union[int, Slice], item: Union[T, Iterable[T]]) -> None:
        if isinstance(index, slice):  # type: ignore[misc]
            raise NotImplementedError('Slice assignment is omitted for simplicity')

        old_item = self._list[index]
        if old_item == item:
            return

        if item in self._set:
            raise ValueError(f'Item {item!r} already present at another index.')

        self._set.remove(old_item)
        self._set.add(item)  # type: ignore
        self._list[index] = item  # type: ignore

    @overload
    def __delitem__(self, index: int) -> None: ...
    @overload
    def __delitem__(self, index: Slice) -> None: ...

    def __delitem__(self, index: Union[int, Slice]) -> None:
        if isinstance(index, slice):  # type: ignore[misc]
            for item in self._list[index]:
                self._set.remove(item)
            del self._list[index]
        else:
            item = self._list[index]
            self._set.remove(item)
            del self._list[index]

    def pop(self, index: int = -1) -> T:
        """Conforms to `list.pop(index)`."""
        item = self._list.pop(index)
        self._set.remove(item)
        return item

    def remove(self, item: T) -> None:
        """Standard Sets raise KeyError, Sequences raise ValueError."""
        if item not in self._set:
            raise KeyError(item)  # Adhering to set behavior
        self.discard(item)

    def clear(self) -> None:
        self._set.clear()
        self._list.clear()

    def count(self, value: T) -> int:
        """O(1) count optimization."""
        return 1 if value in self._set else 0

    def __or__(self, other: Iterable[T]) -> 'IndexedSet[T]':
        res = self.copy()
        res.extend(other)
        return res

    def __and__(self, other: Iterable[T]) -> 'IndexedSet[T]':
        other_set = set(other)
        return self.__class__(item for item in self if item in other_set)

    def __sub__(self, other: Iterable[T]) -> 'IndexedSet[T]':
        other_set = set(other)
        return self.__class__(item for item in self if item not in other_set)

    def __xor__(self, other: Iterable[T]) -> 'IndexedSet[T]':
        other_set = set(other)
        res = self - other_set
        for item in other:
            if item not in self._set:
                res.add(item)
        return res

    def copy(self) -> 'IndexedSet[T]':
        return self.__class__(self)

    def union(self, *others: Iterable[T]) -> 'IndexedSet[T]':
        res = self.copy()
        for other in others:
            res |= other
        return res

    def intersection(self, *others: Iterable[T]) -> 'IndexedSet[T]':
        res = self.copy()
        for other in others:
            res &= other
        return res

    def difference(self, *others: Iterable[T]) -> 'IndexedSet[T]':
        res = self.copy()
        for other in others:
            res -= other
        return res

    def symmetric_difference(self, other: Iterable[T]) -> 'IndexedSet[T]':
        return self ^ other

    def issubset(self, other: Iterable[T]) -> bool:
        return self <= set(other)

    def issuperset(self, other: Iterable[T]) -> bool:
        return self >= set(other)

    def update(self, *others: Iterable[T]) -> None:
        for other in others:
            self |= other

    def intersection_update(self, *others: Iterable[T]) -> None:
        for other in others:
            self &= other

    def difference_update(self, *others: Iterable[T]) -> None:
        for other in others:
            self -= other

    def symmetric_difference_update(self, other: Iterable[T]) -> None:
        self ^= other

    def sort(self, *, key: Optional[Callable[[T], bool]] = None, reverse: bool = False) -> None:
        self._list.sort(key=key, reverse=reverse)

    def __eq__(self, value: object) -> bool:
        if isinstance(value, IndexedSet):
            return self._set == value._set and self._list == value._list
        elif isinstance(value, set):
            return self._set == value
        elif isinstance(value, list):
            return self._list == value
        return NotImplemented

    def __repr__(self) -> str:
        return f'{self.__class__.__name__}({self._list})'

    def __ne__(self, value: object) -> bool:
        return not (self == value)

    def append(self, item: T) -> None:
        if item in self._set:
            raise ValueError(f'Item {item!r} already present!')
        self.add(item)
