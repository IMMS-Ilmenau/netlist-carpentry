import os

import pytest

from netlist_carpentry.core.types.indexed_set import IndexedSet


def test_basics() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert isinstance(s, IndexedSet)
    assert s[0] == 'a'
    assert s[1:] == ['b', 'c']
    assert 'a' in s
    assert 'd' not in s
    for i, entry in enumerate(s):
        assert s[i] == entry

    assert list(s) == ['a', 'b', 'c']
    assert s == ['a', 'b', 'c']
    assert s != ['a', 'c', 'b']
    assert s == {'a', 'b', 'c'}
    assert s == IndexedSet(['a', 'b', 'c'])
    assert s != IndexedSet(['b', 'c', 'a'])
    s[0] = 'd'
    assert s == ['d', 'b', 'c']
    assert s._list == ['d', 'b', 'c']
    assert s._set == {'d', 'b', 'c'}
    with pytest.raises(NotImplementedError):
        s[1:] = ['e', 'f']

    del s[2]
    assert s == ['d', 'b']
    assert s._list == ['d', 'b']
    assert s._set == {'d', 'b'}
    del s[1:]
    assert s == ['d']
    assert s._list == ['d']
    assert s._set == {'d'}


def test_add() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert 'd' not in s
    s.add('d')
    assert 'd' in s
    assert s[3] == 'd'
    assert s == {'a', 'b', 'c', 'd'}

    s.add('d')  # Only added once
    assert 'd' in s
    assert s[3] == 'd'
    assert s == {'a', 'b', 'c', 'd'}


def test_append() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert 'd' not in s
    s.append('d')
    assert 'd' in s
    assert s[3] == 'd'
    assert s == {'a', 'b', 'c', 'd'}
    with pytest.raises(ValueError, match="Item 'd' already present!"):
        s.append('d')


def test_remove() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert 'a' in s
    s.remove('a')
    assert 'a' not in s
    assert s == ['b', 'c']
    with pytest.raises(KeyError):
        s.remove('a')


def test_discard() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert 'a' in s
    s.discard('a')
    assert 'a' not in s
    assert s == ['b', 'c']
    s.discard('a')
    assert 'a' not in s
    assert s == ['b', 'c']


def test_insert() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert 'd' not in s
    s.insert(2, 'd')
    assert 'd' in s
    assert s[2] == 'd'
    assert s == {'a', 'b', 'c', 'd'}
    assert s == ['a', 'b', 'd', 'c']
    with pytest.raises(ValueError, match="Item 'd' already present!"):
        s.insert(2, 'd')


def test_pop() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert 'a' in s
    c = s.pop()
    assert c == 'c'
    assert 'c' not in s
    assert s == ['a', 'b']
    b = s.pop()
    assert c == 'c'
    assert b == 'b'
    assert 'c' not in s
    assert 'b' not in s
    assert s == ['a']
    a = s.pop()
    assert a == 'a'
    assert b == 'b'
    assert c == 'c'
    assert s == []
    with pytest.raises(IndexError):
        s.pop()


def test_clear() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert s._list == ['a', 'b', 'c']
    assert s._set == {'a', 'b', 'c'}
    s.clear()
    assert s._list == []
    assert s._set == {0} - {0}  # Funny eyes <=> empty set


def test_count() -> None:
    s = IndexedSet(['a', 'b', 'c'])
    assert s.count('a') == 1
    s.add('a')  # Not added again
    assert s.count('a') == 1
    assert s.count('b') == 1
    assert s.count('c') == 1
    assert s.count('d') == 0


def test_set_methods() -> None:
    s1 = IndexedSet(['a', 'b', 'c', 'd'])
    s2 = IndexedSet(['a', 'e', 'f', 'g'])
    s3 = IndexedSet(['a'])

    assert s1.difference(s2) == {'b', 'c', 'd'}
    assert s2.difference(s1) == {'e', 'f', 'g'}
    assert s1.intersection(s2) == {'a'}
    assert s1.issubset(s2) is False
    assert s1.issubset(s3) is False
    assert s3.issubset(s1) is True
    assert s3.issubset(s2) is True
    assert s3.issubset(s3) is True
    assert s1.issuperset(s1) is True
    assert s1.issuperset(s2) is False
    assert s1.issuperset(s3) is True
    assert s2.issuperset(s3) is True
    assert s3.issuperset(s2) is False
    assert s3.issuperset(s3) is True
    assert s1.union(s2) == {'a', 'b', 'c', 'd', 'e', 'f', 'g'}
    assert s2.union(s1) == {'a', 'b', 'c', 'd', 'e', 'f', 'g'}
    assert s1.union(s3) == {'a', 'b', 'c', 'd'}
    assert s3.union(s3) == {'a'}
    assert s1.symmetric_difference(s2) == {'b', 'c', 'd', 'e', 'f', 'g'}
    assert s2.symmetric_difference(s1) == {'b', 'c', 'd', 'e', 'f', 'g'}
    assert s1.symmetric_difference(s3) == {'b', 'c', 'd'}


def test_update() -> None:
    s1 = IndexedSet(['a', 'b', 'c', 'd'])
    s2 = IndexedSet(['a', 'e', 'f', 'g'])

    s1.update(s2)
    assert s1 == {'a', 'b', 'c', 'd', 'e', 'f', 'g'}
    assert s2 == {'a', 'e', 'f', 'g'}

    s1.intersection_update(s2)
    assert s1 == {'a', 'e', 'f', 'g'}
    assert s2 == {'a', 'e', 'f', 'g'}

    s1 = IndexedSet(['a', 'b', 'c', 'd'])
    s1.symmetric_difference_update(s2)
    assert s1 == {'b', 'c', 'd', 'e', 'f', 'g'}
    assert s2 == {'a', 'e', 'f', 'g'}

    s1 = IndexedSet(['a', 'b', 'c', 'd'])
    s1.difference_update(s2)
    assert s1 == {'b', 'c', 'd'}
    assert s2 == {'a', 'e', 'f', 'g'}


if __name__ == '__main__':
    file_name = os.path.basename(__file__)
    pytest.main(args=['-k', file_name])
