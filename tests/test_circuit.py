import json
import os
from copy import copy
from pathlib import Path

import pytest

from netlist_carpentry import Circuit, Direction, Module, ReadConfig, read, run_equiv, run_eqy
from netlist_carpentry.core.enums.signal import Signal
from netlist_carpentry.core.exceptions import (
    IdentifierConflictError,
    ObjectNotFoundError,
    PathResolutionError,
    SignalAssignmentError,
    YosysError,
)
from netlist_carpentry.core.netlist_elements.element_path import (
    ElementPath,
    InstancePath,
    ModulePath,
    PortPath,
    PortSegmentPath,
    WirePath,
    WireSegmentPath,
)
from netlist_carpentry.core.netlist_elements.mixins.metadata import METADATA_DICT
from netlist_carpentry.utils.gate_lib import AndGate


@pytest.fixture
def empty_circuit() -> Circuit:
    return Circuit(name='test_circuit')


@pytest.fixture
def connected_circuit() -> Circuit:
    from utils import connected_circuit

    return connected_circuit()


@pytest.fixture()
def dff_circuit() -> Circuit:
    from utils import dff_circuit

    return dff_circuit()


@pytest.fixture
def uniquify_circuit() -> Circuit:
    return read('tests/files/uniquify_module.v', top='uniquify_module')


def test_circuit_creation(empty_circuit: Circuit) -> None:
    assert empty_circuit.name == 'test_circuit'
    assert empty_circuit.modules == {}
    assert empty_circuit.module_count == 0
    assert len(empty_circuit) == 0
    assert empty_circuit.creator == ''
    assert len(empty_circuit) == 0
    assert empty_circuit.instances == {}
    with pytest.raises(IndexError):
        empty_circuit.first


def test_add_module(empty_circuit: Circuit) -> None:
    m = Module(name='testModule')
    added = empty_circuit.add_module(m)

    assert added == m
    assert empty_circuit.module_count == 1
    assert len(empty_circuit) == 1
    assert 'testModule' in empty_circuit
    assert empty_circuit['testModule'] == m
    assert empty_circuit.modules['testModule'] == m
    assert empty_circuit.first == m
    assert m.has_circuit
    assert m.circuit == empty_circuit
    assert empty_circuit.instances == {}

    m2 = Module(name='testModule', parameters={'foo': 'bar'})
    with pytest.raises(IdentifierConflictError):
        empty_circuit.add_module(m2)
    c2 = empty_circuit.model_copy(deep=True)
    with pytest.raises(IdentifierConflictError):  # fetch_existing, but modules differ
        empty_circuit.add_module(m2, fetch_existing=True)
    m22 = empty_circuit.add_module(m, fetch_existing=True)
    assert m22 != m2
    assert m22 == m
    assert c2 == empty_circuit
    assert empty_circuit.module_count == 1
    assert len(empty_circuit) == 1
    assert empty_circuit.first == m

    m2 = empty_circuit.add_module(Module(name='m2'))
    m3 = Module(name='m3')
    m3.create_instance(m2, 'm2_inst')
    empty_circuit.add_module(m3)
    assert empty_circuit.instances['m2'] == [InstancePath(raw='m3.m2_inst')]


def test_add_from_circuit(empty_circuit: Circuit, connected_circuit: Circuit) -> None:
    added = empty_circuit.add_from_circuit(connected_circuit)
    assert added == connected_circuit.modules
    assert 'test_module1' in added
    assert 'wrapper' in added
    assert connected_circuit.module_count == 2
    assert empty_circuit.module_count == 2
    assert added['test_module1'].circuit == empty_circuit
    assert added['wrapper'].circuit == empty_circuit
    assert empty_circuit.instances == {
        'test_module1': [InstancePath(raw='wrapper.I_cm')],
        '§adffe': [InstancePath(raw='test_module1.dff_inst')],
        '§and': [InstancePath(raw='test_module1.and_inst')],
        '§not': [InstancePath(raw='test_module1.not_inst')],
        '§or': [InstancePath(raw='test_module1.or_inst')],
        '§xor': [InstancePath(raw='test_module1.xor_inst')],
    }
    for m in connected_circuit:
        assert id(m) == id(empty_circuit[m.name])
        m.create_wire('ABC')
        assert 'ABC' in empty_circuit[m.name].wires

    with pytest.raises(IdentifierConflictError):
        empty_circuit.add_from_circuit(connected_circuit)


def test_add_from_circuit_file(empty_circuit: Circuit) -> None:
    adder_c = read('tests/files/simpleAdder.v')
    added = empty_circuit.add_from_circuit('tests/files/simpleAdder.v')
    assert added == adder_c.modules
    assert 'simpleAdder' in added
    assert empty_circuit.module_count == 1
    assert added['simpleAdder'].circuit == empty_circuit
    assert '§adff' in empty_circuit.instances
    assert len(empty_circuit.instances['§adff']) == 1
    assert '§add' in empty_circuit.instances
    assert len(empty_circuit.instances['§add']) == 1

    with pytest.raises(IdentifierConflictError):
        empty_circuit.add_from_circuit('tests/files/simpleAdder.v')

    with pytest.raises(YosysError):
        empty_circuit.add_from_circuit('bad_path')


def test_create_module(empty_circuit: Circuit) -> None:
    created = empty_circuit.create_module('testModule')

    assert created.name == 'testModule'
    assert empty_circuit.module_count == 1
    assert len(empty_circuit) == 1
    assert created.circuit == empty_circuit
    assert empty_circuit.instances == {}

    with pytest.raises(IdentifierConflictError):
        empty_circuit.create_module('testModule')
    assert empty_circuit.module_count == 1
    assert len(empty_circuit) == 1


def test_copy_module(empty_circuit: Circuit) -> None:
    created = empty_circuit.create_module('testModule')
    assert len(empty_circuit) == 1

    p = created.create_port('p')
    w = created.create_wire('w')
    inst = created.create_instance(empty_circuit.create_module('m2'), 'inst')
    created.parameters.foo = 'bar'

    copy = empty_circuit.copy_module(empty_circuit['testModule'], 'copy')

    assert len(empty_circuit) == 3
    assert copy.name == 'copy'
    assert len(copy.ports) == 1
    assert p.raw_path == 'testModule.p'
    assert copy.ports['p'].raw_path == 'copy.p'
    assert copy.ports['p'].direction == Direction.UNKNOWN
    assert copy.ports['p'].width == 1
    assert w.raw_path == 'testModule.w'
    assert copy.wires['w'].raw_path == 'copy.w'
    assert copy.wires['w'].width == 1
    assert inst.raw_path == 'testModule.inst'
    assert copy.instances['inst'].raw_path == 'copy.inst'

    copy2 = empty_circuit.copy_module('testModule', 'copy2')

    assert len(empty_circuit) == 4
    assert copy2.name == 'copy2'
    assert len(copy2.ports) == 1
    assert p.raw_path == 'testModule.p'
    assert copy2.ports['p'].raw_path == 'copy2.p'
    assert w.raw_path == 'testModule.w'
    assert copy2.wires['w'].raw_path == 'copy2.w'
    assert inst.raw_path == 'testModule.inst'
    assert copy2.instances['inst'].raw_path == 'copy2.inst'

    with pytest.raises(ObjectNotFoundError):
        empty_circuit.copy_module('abc', 'faaaf')


def test_remove_module(empty_circuit: Circuit) -> None:
    m = Module(name='testModule')
    m.create_instance(AndGate, 'and_inst')
    empty_circuit.add_module(m)
    empty_circuit.set_top(m)
    assert empty_circuit.module_count == 1
    assert len(empty_circuit) == 1
    assert empty_circuit['testModule'] == m
    assert empty_circuit.modules['testModule'] == m
    assert empty_circuit.top_name == 'testModule'
    assert empty_circuit.instances == {'§and': [InstancePath(raw='testModule.and_inst')]}

    empty_circuit.remove_module(m)
    assert empty_circuit.module_count == 0
    assert len(empty_circuit) == 0
    assert empty_circuit.top_name == ''
    assert empty_circuit.instances == {'§and': []}

    with pytest.raises(ObjectNotFoundError):
        empty_circuit.remove_module(m.name)
    assert empty_circuit.module_count == 0
    assert len(empty_circuit) == 0

    m2 = Module(name='m2')
    empty_circuit.modules['m3'] = Module(name='m3')
    empty_circuit.modules['m3'].create_instance(m2, 'm2_inst')
    empty_circuit.instances['m2'] = [InstancePath(raw='m3.m2_inst')]
    assert 'm3' in empty_circuit
    assert InstancePath(raw='m3.m2_inst') in empty_circuit.instances['m2']

    empty_circuit.remove_module('m3')
    assert 'm3' not in empty_circuit
    assert InstancePath(raw='m3.m2_inst') not in empty_circuit.instances['m2']

    empty_circuit.modules['m3'] = Module(name='m3')
    empty_circuit.modules['m3'].create_instance(m2, 'm2_inst')
    empty_circuit.instances.pop('m2')
    empty_circuit.remove_module('m3')
    assert 'm3' not in empty_circuit
    assert 'm2' not in empty_circuit.instances


def test_get_module(empty_circuit: Circuit) -> None:
    m = Module(name='testModule')
    empty_circuit.add_module(m)

    m2 = empty_circuit.get_module(m.name)

    assert m2 == m
    assert m2 == empty_circuit['testModule']
    assert m2 == empty_circuit.modules['testModule']

    m3 = empty_circuit.get_module('invalid')

    assert m3 is None


def test_get_module_idx(empty_circuit: Circuit) -> None:
    get_m = empty_circuit.get_module_at_idx(0)
    assert get_m is None
    with pytest.raises(IndexError):
        empty_circuit.first

    m = Module(name='testModule')
    empty_circuit.add_module(m)
    get_m = empty_circuit.get_module_at_idx(0)
    assert get_m is m
    assert empty_circuit.first == m
    get_m = empty_circuit.get_module_at_idx(1)
    assert get_m is None

    m2 = Module(name='testModule2')
    empty_circuit.add_module(m2)
    get_m = empty_circuit.get_module_at_idx(0)
    assert get_m is m
    get_m = empty_circuit.get_module_at_idx(1)
    assert get_m is m2
    get_m = empty_circuit.get_module_at_idx(2)
    assert get_m is None


def test_set_top_module(connected_circuit: Circuit) -> None:
    assert connected_circuit.top_name == 'wrapper'
    assert connected_circuit.top == connected_circuit['wrapper']
    assert connected_circuit.has_top

    with pytest.raises(ObjectNotFoundError):
        connected_circuit.set_top('')
    assert connected_circuit.top_name == 'wrapper'
    assert connected_circuit.top == connected_circuit['wrapper']
    assert connected_circuit.has_top

    connected_circuit.set_top(None)
    assert connected_circuit.top_name == ''
    with pytest.raises(ObjectNotFoundError):
        assert connected_circuit.top
    assert not connected_circuit.has_top

    connected_circuit.set_top('test_module1')
    assert connected_circuit.top_name == 'test_module1'
    assert connected_circuit.top == connected_circuit['test_module1']
    assert connected_circuit.has_top

    connected_circuit._top_name = ''
    assert connected_circuit.top_name == ''
    with pytest.raises(ObjectNotFoundError):
        assert connected_circuit.top
    assert not connected_circuit.has_top


def test_get_from_path(connected_circuit: Circuit) -> None:
    path_inst = PortPath(raw='')
    with pytest.raises(PathResolutionError):
        inst = connected_circuit.get_from_path(path_inst)

    path_inst = None
    with pytest.raises(PathResolutionError):
        inst = connected_circuit.get_from_path(path_inst)

    path_inst = ModulePath(raw='wrapper.lool')
    with pytest.raises(PathResolutionError):
        inst = connected_circuit.get_from_path(path_inst)

    path_inst = ModulePath(raw='nonexistent_module')
    with pytest.raises(ObjectNotFoundError):
        inst = connected_circuit.get_from_path(path_inst)

    path_inst = ModulePath(raw='wrapper')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['wrapper']

    path_inst = PortPath(raw='wrapper.in1')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['wrapper'].ports['in1']

    path_inst = InstancePath(raw='wrapper.I_cm')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['wrapper'].instances['I_cm']

    path_inst = InstancePath(raw='wrapper.I_cm.non_existing_inst.non_existing')
    with pytest.raises(PathResolutionError):
        inst = connected_circuit.get_from_path(path_inst)

    path_inst = PortPath(raw='wrapper.I_cm.in1')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['wrapper'].instances['I_cm'].ports['in1']

    path_inst = InstancePath(raw='wrapper.I_cm.and_inst')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['test_module1'].instances['and_inst']

    path_inst = PortPath(raw='wrapper.I_cm.and_inst.A')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['test_module1'].instances['and_inst'].ports['A']

    path_inst = PortSegmentPath(raw='wrapper.I_cm.and_inst.A.0')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['test_module1'].instances['and_inst'].ports['A'][0]

    path_inst = WirePath(raw='wrapper.in1')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['wrapper'].wires['in1']

    path_inst = ElementPath(raw='wrapper.in1')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['wrapper'].ports['in1']

    path_inst = ElementPath(raw='wrapper.I_cm')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['wrapper'].instances['I_cm']

    path_inst = ElementPath(raw='wrapper.I_cm.and_inst.A.0')
    inst = connected_circuit.get_from_path(path_inst)
    assert inst == connected_circuit['test_module1'].instances['and_inst'].ports['A'][0]


def test_get_from_path_overload(connected_circuit: Circuit) -> None:
    with pytest.raises(PathResolutionError):
        connected_circuit.get_from_path('')

    raw_path = 'wrapper'
    inst = connected_circuit.get_from_path(raw_path)
    assert inst == connected_circuit['wrapper']

    raw_path = 'wrapper.in1'
    inst = connected_circuit.get_from_path(raw_path)
    assert inst == connected_circuit['wrapper'].ports['in1']

    raw_path = 'wrapper.I_cm'
    inst = connected_circuit.get_from_path(raw_path)
    assert inst == connected_circuit['wrapper'].instances['I_cm']

    raw_path = 'wrapper.I_cm.in1'
    inst = connected_circuit.get_from_path(raw_path)
    assert inst == connected_circuit['wrapper'].instances['I_cm'].ports['in1']

    raw_path = 'wrapper.I_cm.and_inst'
    inst = connected_circuit.get_from_path(raw_path)
    assert inst == connected_circuit['test_module1'].instances['and_inst']

    raw_path = 'wrapper.I_cm.and_inst.A'
    inst = connected_circuit.get_from_path(raw_path)
    assert inst == connected_circuit['test_module1'].instances['and_inst'].ports['A']

    raw_path = 'wrapper.I_cm.and_inst.A.0'
    inst = connected_circuit.get_from_path(raw_path)
    assert inst == connected_circuit['test_module1'].instances['and_inst'].ports['A'][0]


def test_get_path_from_str(connected_circuit: Circuit) -> None:
    bad_path = ''
    with pytest.raises(PathResolutionError):
        assert connected_circuit.get_path_from_str(bad_path)

    bad_path = 'abc'
    with pytest.raises(PathResolutionError):
        assert connected_circuit.get_path_from_str(bad_path)

    bad_path = 'wrapper.abc'
    with pytest.raises(PathResolutionError):
        assert connected_circuit.get_path_from_str(bad_path)

    bad_path = 'wrapper.in1.abc'
    with pytest.raises(PathResolutionError):
        assert connected_circuit.get_path_from_str(bad_path)

    bad_path = 'wrapper.I_cm.abc'
    with pytest.raises(PathResolutionError):
        assert connected_circuit.get_path_from_str(bad_path)

    bad_path = 'wrapper.I_cm.and_inst.abc'
    with pytest.raises(PathResolutionError):
        assert connected_circuit.get_path_from_str(bad_path)

    raw_path = 'wrapper.in1'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == connected_circuit['wrapper'].ports['in1'].path

    raw_path = 'wrapper.in1'
    with pytest.raises(PathResolutionError):
        connected_circuit.get_path_from_str(raw_path, '!')

    raw_path = 'test_module1.wire_and.3'
    with pytest.raises(PathResolutionError):
        connected_circuit.get_path_from_str(raw_path, '.')

    raw_path = 'wrapper/in1'
    inst = connected_circuit.get_path_from_str(raw_path, '/')
    assert inst == connected_circuit['wrapper'].ports['in1'].path

    raw_path = 'wrapper.in1.0'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == connected_circuit['wrapper'].ports['in1'][0].path

    raw_path = 'wrapper.I_cm'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == connected_circuit['wrapper'].instances['I_cm'].path

    raw_path = 'wrapper.I_cm.in1'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == connected_circuit['wrapper'].instances['I_cm'].ports['in1'].path

    raw_path = 'wrapper.I_cm.and_inst'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == InstancePath(raw='wrapper.I_cm.and_inst')

    raw_path = 'wrapper.I_cm.and_inst.A'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == PortPath(raw='wrapper.I_cm.and_inst.A')

    raw_path = 'wrapper.I_cm.and_inst.A.0'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == PortSegmentPath(raw='wrapper.I_cm.and_inst.A.0')

    raw_path = 'wrapper.I_cm.wire_and'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == WirePath(raw='wrapper.I_cm.wire_and')

    raw_path = 'wrapper.I_cm.wire_and.0'
    inst = connected_circuit.get_path_from_str(raw_path)
    assert inst == WireSegmentPath(raw='wrapper.I_cm.wire_and.0')


def test_sync_instances(connected_circuit: Circuit) -> None:
    instances = connected_circuit.instances.copy()
    connected_circuit.instances.clear()
    assert instances != connected_circuit.instances
    assert not connected_circuit.instances

    connected_circuit.sync_instances()
    assert instances == connected_circuit.instances


def test_update_instance(connected_circuit: Circuit) -> None:
    inst_path = connected_circuit.instances['§and'][0]
    inst = connected_circuit.get_from_path(inst_path)
    inst.instance_type = 'new_and'
    assert '§and' in connected_circuit.instances
    assert connected_circuit.instances['§and'] == [inst.path]

    connected_circuit.update_instance(inst.path, '§and')
    assert '§and' not in connected_circuit.instances
    assert 'new_and' in connected_circuit.instances
    assert connected_circuit.instances['new_and'] == [inst.path]

    and_inst2_path = copy(inst.path).replace('and_inst', 'and_inst2')
    connected_circuit.instances['new_and'].append(and_inst2_path)
    inst.instance_type = 'new_and2'
    assert connected_circuit.instances['new_and'] == [inst.path, and_inst2_path]
    connected_circuit.update_instance(inst, 'new_and')
    assert '§and' not in connected_circuit.instances
    assert 'new_and' in connected_circuit.instances
    assert 'new_and2' in connected_circuit.instances
    assert connected_circuit.instances['new_and'] == [and_inst2_path]
    assert connected_circuit.instances['new_and2'] == [inst.path]


def test_update_instance_none(connected_circuit: Circuit) -> None:
    m = connected_circuit['test_module1']
    assert len(connected_circuit.instances['§and']) == 1
    inst = AndGate(name='and_inst2', module=m)
    assert len(connected_circuit.instances['§and']) == 2  # Updates automatically when instance is created
    assert connected_circuit.instances['§and'] == [InstancePath(raw='test_module1.and_inst'), inst.path]

    # Call to update_instance is now redundant, since instance now automatically updates the circuit's instances dictionary
    connected_circuit.update_instance(inst)
    assert len(connected_circuit.instances['§and']) == 2
    assert connected_circuit.instances['§and'] == [InstancePath(raw='test_module1.and_inst'), inst.path]


def test_uniquify() -> None:
    c = Circuit(name='c')
    m1 = c.create_module('m1')
    m2 = c.create_module('m2')

    i0 = m2.create_instance(m1, 'inst1')
    i1 = m2.create_instance(m1, 'inst2')
    i2 = m2.create_instance(m1, 'inst3')

    with pytest.raises(ObjectNotFoundError):
        c.uniquify('nonexistent')

    assert len(c.instances) == 1  # m2 has no instances, thus total length is only 1
    assert len(c.instances['m1']) == 3
    assert c.instances['m1'] == [InstancePath(raw='m2.inst1'), InstancePath(raw='m2.inst2'), InstancePath(raw='m2.inst3')]
    assert 'm1' in c
    mapping = c.uniquify(m1)
    assert mapping == {i0.path: 'm1_0', i1.path: 'm1_1', i2.path: 'm1_2'}
    assert 'm1' not in c
    assert len(c.instances) == 3
    assert c.instances['m1_0'] == [i0.path]
    assert c.instances['m1_1'] == [i1.path]
    assert c.instances['m1_2'] == [i2.path]
    assert i0.instance_type == 'm1_0'
    assert i1.instance_type == 'm1_1'
    assert i2.instance_type == 'm1_2'

    mapping = c.uniquify()  # Nothing changed
    assert mapping == {}
    assert len(c.instances) == 3
    assert c.instances['m1_0'] == [i0.path]
    assert c.instances['m1_1'] == [i1.path]
    assert c.instances['m1_2'] == [i2.path]


def test_uniquify_keep_original_module() -> None:
    c = Circuit(name='c')
    m1 = c.create_module('m1')
    m2 = c.create_module('m2')

    i0 = m2.create_instance(m1, 'inst1')
    i1 = m2.create_instance(m1, 'inst2')
    i2 = m2.create_instance(m1, 'inst3')

    assert len(c.instances) == 1  # m2 has no instances, thus total length is only 1
    assert len(c.instances['m1']) == 3
    assert c.instances['m1'] == [InstancePath(raw='m2.inst1'), InstancePath(raw='m2.inst2'), InstancePath(raw='m2.inst3')]
    mapping = c.uniquify(m1, keep_original_module=True)
    assert mapping == {i0.path: 'm1_0', i1.path: 'm1_1', i2.path: 'm1_2'}
    assert 'm1' in c
    assert len(c.instances) == 3
    assert c.instances['m1'] == []  # Not anymore in instances dict
    assert c.instances['m1_0'] == [i0.path]
    assert c.instances['m1_1'] == [i1.path]
    assert c.instances['m1_2'] == [i2.path]
    assert i0.instance_type == 'm1_0'
    assert i1.instance_type == 'm1_1'
    assert i2.instance_type == 'm1_2'


def test_uniquify_paths(uniquify_circuit: Circuit) -> None:
    mapping = uniquify_circuit.uniquify()
    assert len(mapping) == 4
    assert mapping[InstancePath(raw='uniquify_module.I1')] == 'inner_module_0'
    assert mapping[InstancePath(raw='uniquify_module.I2')] == 'inner_module_1'
    assert mapping[InstancePath(raw='uniquify_module.I3')] == 'inner_module_2'
    assert mapping[InstancePath(raw='uniquify_module.I4')] == 'inner_module_3'

    m = uniquify_circuit['inner_module_0']
    for inst in m.instances.values():
        assert 'inner_module_0' in inst.path.parts
        assert 'inner_module' not in inst.path.parts
        for port in inst.ports.values():
            assert 'inner_module_0' in port.path.parts
            assert 'inner_module' not in port.path.parts
            for _, ps in port:
                assert 'inner_module_0' in ps.path.parts
                assert 'inner_module' not in ps.path.parts
                assert 'inner_module_0' in ps.ws_path.parts
                assert 'inner_module' not in ps.ws_path.parts
    for port in m.ports.values():
        assert 'inner_module_0' in port.path.parts
        assert 'inner_module' not in port.path.parts
        for _, ps in port:
            assert 'inner_module_0' in ps.path.parts
            assert 'inner_module' not in ps.path.parts
            assert 'inner_module_0' in ps.ws_path.parts
            assert 'inner_module' not in ps.ws_path.parts
    for wire in m.wires.values():
        assert 'inner_module_0' in wire.path.parts
        assert 'inner_module' not in wire.path.parts
        for _, ws in wire:
            assert 'inner_module_0' in ws.path.parts
            assert 'inner_module' not in ws.path.parts
            for wsps in ws.port_segments:
                assert 'inner_module_0' in wsps.ws_path.parts
                assert 'inner_module' not in wsps.ws_path.parts


def test_flatten() -> None:
    orig = Path('tests/files/dff_circuit_only_pos.v')
    dff_circuit = read(orig, top='Top')
    m2 = dff_circuit['M2']
    m21 = dff_circuit['M21']
    assert len(m2.submodules) == 2
    assert m2.instances['m21'] in m2.submodules
    assert m2.instances['m22'] in m2.submodules

    dff = m21.instances_by_types['§dff'][0]
    m21_inst = m2.instances['m21']
    m21_conn = m21_inst.connections
    dff_circuit.flatten(skip_modules=['M22'])
    assert 'M1' not in dff_circuit.instances
    assert 'M2' not in dff_circuit.instances
    assert 'M21' not in dff_circuit.instances
    assert 'M22' in dff_circuit.instances  # Still present, since skipped

    flat = Path('tests/files/gen/circuit_flat.v')
    dff_circuit.write(flat, overwrite=True)
    assert len(m2.submodules) == 1
    assert f'm21_{dff.name}' in m2.instances
    dff_m2 = m2.instances[f'm21_{dff.name}']
    assert dff_m2.ports['D'][0].raw_ws_path == m21_conn['A'][0].raw
    assert dff_m2.ports['Q'][0].raw_ws_path == m21_conn['Y'][0].raw
    assert dff_m2.ports['CLK'][0].raw_ws_path == m21_conn['CLK'][0].raw

    proc1 = run_equiv(orig, flat, 'Top', 'Top')
    proc2 = run_eqy([orig], [flat], 'Top', 'Top', overwrite=True)
    if proc1.returncode != 0 and proc2.returncode != 0:
        pytest.xfail('EQY and equiv cannot prove equivalence, but there also seems to be a bug...')


def test_flatten_no_skip() -> None:
    orig = Path('tests/files/dff_circuit_only_pos.v')
    dff_circuit = read(orig, top='Top')
    dff_circuit.flatten()
    assert 'M1' not in dff_circuit.instances
    assert 'M2' not in dff_circuit.instances
    assert 'M21' not in dff_circuit.instances
    assert 'M22' not in dff_circuit.instances


def test_create_blackbox_modules(connected_circuit: Circuit) -> None:
    connected_circuit.first.create_instance(Module(name='foo'), 'foo_inst')
    connected_circuit.modules.pop('foo')

    assert 'foo' not in connected_circuit
    connected_circuit.create_blackbox_modules()
    assert 'foo' in connected_circuit


def test_create_blackbox_modules_with_ports(connected_circuit: Circuit) -> None:
    m = Module(name='foo')
    m.create_port('A', 'in')
    m.create_port('B', 'inout', width=2, offset=1)
    m.create_port('C')
    m.create_port('Q', 'out')
    m.create_port('Y', 'output')
    inst = connected_circuit.first.create_instance(m, 'foo_inst')
    assert m.ports['B'].offset == 1
    assert inst.ports['B'].offset == 0  # Offset is not copied from the module in the instance already, all segments are moved downward to start at 0
    connected_circuit.modules.pop('foo')

    assert 'foo' not in connected_circuit
    connected_circuit.create_blackbox_modules()
    assert 'foo' in connected_circuit
    assert connected_circuit['foo'].ports['A'].direction is Direction.IN
    assert connected_circuit['foo'].ports['A'].width == 1
    assert connected_circuit['foo'].ports['A'].offset == 0
    assert connected_circuit['foo'].ports['B'].direction is Direction.IN_OUT
    assert connected_circuit['foo'].ports['B'].width == 2
    assert connected_circuit['foo'].ports['B'].offset == 0
    assert connected_circuit['foo'].ports['C'].direction is Direction.UNKNOWN
    assert connected_circuit['foo'].ports['C'].width == 1
    assert connected_circuit['foo'].ports['C'].offset == 0
    assert connected_circuit['foo'].ports['Q'].direction is Direction.OUT
    assert connected_circuit['foo'].ports['Q'].width == 1
    assert connected_circuit['foo'].ports['Q'].offset == 0
    assert connected_circuit['foo'].ports['Y'].direction is Direction.OUT
    assert connected_circuit['foo'].ports['Y'].width == 1
    assert connected_circuit['foo'].ports['Y'].offset == 0


def test_connected_circuit(connected_circuit: Circuit) -> None:
    assert connected_circuit.creator == 'SomeCreator'
    assert connected_circuit.module_count == 2
    assert 'test_module1' in connected_circuit.modules
    assert 'wrapper' in connected_circuit.modules
    assert set(connected_circuit.modules.keys()) == {'test_module1', 'wrapper'}
    for module in connected_circuit:
        assert module.name == 'test_module1' or module.name == 'wrapper'

    wrapper = connected_circuit.get_module('wrapper')
    test_module1 = connected_circuit.get_module('test_module1')
    test_module_inst = wrapper.get_instance('I_cm')
    assert wrapper.ports.keys() == test_module1.ports.keys()
    assert wrapper.submodules == [test_module_inst]
    for pname in wrapper.ports:
        assert test_module_inst.ports[pname][0].ws_path == wrapper.ports[pname][0].ws_path


def test_set_signal(connected_circuit: Circuit) -> None:
    raw_path = 'faafn.foofn'
    with pytest.raises(PathResolutionError):
        connected_circuit.set_signal(raw_path, '0')

    raw_path = 'wrapper.in1'
    connected_circuit.set_signal(raw_path, '0')
    assert connected_circuit['wrapper'].ports['in1'].signal == Signal.LOW

    raw_path = 'wrapper.I_cm'
    with pytest.raises(SignalAssignmentError):
        connected_circuit.set_signal(raw_path, Signal.HIGH)

    raw_path = 'wrapper.I_cm.in1'
    connected_circuit.set_signal(raw_path, '1')
    assert connected_circuit['wrapper'].instances['I_cm'].ports['in1'].signal == Signal.HIGH

    raw_path = 'wrapper.I_cm.and_inst'
    with pytest.raises(SignalAssignmentError):
        connected_circuit.set_signal(raw_path, Signal.LOW)

    raw_path = 'wrapper.I_cm.and_inst.A'
    connected_circuit.set_signal(raw_path, Signal.HIGH)
    assert connected_circuit['test_module1'].instances['and_inst'].ports['A'].signal == Signal.HIGH

    raw_path = 'wrapper.I_cm.and_inst.A.0'
    connected_circuit.set_signal(raw_path, Signal.LOW)
    assert connected_circuit['test_module1'].instances['and_inst'].ports['A'][0].signal == Signal.LOW


def test_write(connected_circuit: Circuit) -> None:
    vpath = 'tests/files/gen/connected_circuit.v'
    if os.path.exists(vpath):
        os.remove(vpath)
    connected_circuit.write(vpath)
    assert os.path.exists(vpath)


@pytest.mark.skipif(os.environ.get('EQY_MISSING') == 'true', reason='EQY missing in CI')
def test_prove_equivalence(connected_circuit: Circuit) -> None:
    vpath = Path('tests/files/gen/connected_circuit.v')
    connected_circuit.write(vpath, True)
    eqy_path = Path('tests/files/gen/eqy_script.eqy')
    process = connected_circuit.prove_equivalence([vpath], Path('tests/files/gen/eqy_out'), eqy_script_path=eqy_path)
    assert eqy_path.exists()
    assert process.returncode == 0
    os.remove(eqy_path)
    assert not eqy_path.exists()

    with pytest.raises(YosysError, match=r"ERROR: Module `nonexisting_module' not found!"):
        connected_circuit.prove_equivalence([vpath], Path('tests/files/gen/eqy_out'), gold_top_module='nonexisting_module', quiet=True)


@pytest.mark.skipif(os.environ.get('EQY_MISSING') == 'true', reason='EQY missing in CI')
def test_prove_equivalence_other_circuit(connected_circuit: Circuit) -> None:
    vpath = Path('tests/files/gen/connected_circuit.v')
    other_circuit = read(vpath)
    connected_circuit.write(vpath, True)
    process = connected_circuit.prove_equivalence(other_circuit, Path('tests/files/gen/eqy_out'))

    assert process.returncode == 0


def test_optimize(connected_circuit: Circuit) -> None:
    connected_module = connected_circuit.modules['test_module1']
    assert len(connected_module.wires) == 12
    assert len(connected_module.instances) == 5
    any_removed = connected_circuit.optimize()  # Removes unused wire "en"
    assert any_removed
    assert len(connected_module.wires) == 11
    assert len(connected_module.instances) == 5

    any_removed = connected_circuit.optimize()  # Nothing removed
    assert not any_removed
    assert len(connected_module.wires) == 11
    assert len(connected_module.instances) == 5

    connected_module.disconnect(connected_module.ports['out'][0])
    any_removed = connected_circuit.optimize()  # Removes now unused wire "out" and instance
    assert any_removed
    assert len(connected_module.wires) == 10
    assert len(connected_module.instances) == 4

    connected_module.disconnect(connected_module.ports['out_ff'][0])
    any_removed = connected_circuit.optimize()  # Removes now unused wire "out_ff" and all connected instances
    assert any_removed
    assert len(connected_module.wires) == 0
    assert len(connected_module.instances) == 0


def test_optimize_circuit(connected_circuit: Circuit) -> None:
    m1 = connected_circuit.create_module('m1')
    m2 = connected_circuit.create_module('m2')
    m3 = connected_circuit.create_module('m3')
    m1.create_instance(m2, 'I_m2')
    m2.create_instance(m3, 'I_m3')

    has_changed = connected_circuit.optimize()
    assert has_changed
    assert m1 not in connected_circuit
    assert m2 not in connected_circuit
    assert m3 not in connected_circuit

    has_changed = connected_circuit.optimize()
    assert not has_changed


def test_check_circuit(connected_circuit: Circuit) -> None:
    report = connected_circuit.check()
    assert report
    assert report.any_without_load  # Unconnected en wire
    for m in connected_circuit:
        assert m.name in report.comb_loops  # Module name index is present...
        assert not report.comb_loops[m.name]  # ...but no comb loops found
    assert not report.has_comb_loops

    connected_circuit['test_module1'].remove_wire('en')
    report = connected_circuit.check()
    assert not report
    assert not report.any_without_load  # Unconnected en wire
    assert not report.has_comb_loops


def test_evaluate(connected_circuit: Circuit) -> None:
    wrapper = connected_circuit.get_module('wrapper')
    in1 = wrapper.get_port('in1')
    in2 = wrapper.get_port('in2')
    in3 = wrapper.get_port('in3')
    in4 = wrapper.get_port('in4')
    clk = wrapper.get_port('clk')
    rst = wrapper.get_port('rst')
    out = wrapper.get_port('out')
    out_ff = wrapper.get_port('out_ff')

    in1.set_signal(Signal.LOW)
    in2.set_signal(Signal.LOW)
    in3.set_signal(Signal.LOW)
    in4.set_signal(Signal.LOW)
    clk.set_signal(Signal.LOW)
    rst.set_signal(Signal.HIGH)
    connected_circuit.evaluate()

    assert out.signal == Signal.HIGH
    assert out_ff.signal == Signal.UNDEFINED

    in1.set_signal(Signal.LOW)
    in2.set_signal(Signal.LOW)
    in3.set_signal(Signal.LOW)
    in4.set_signal(Signal.LOW)
    clk.set_signal(Signal.LOW)
    rst.set_signal(Signal.LOW)
    connected_circuit.evaluate()

    in1.set_signal(Signal.LOW)
    in2.set_signal(Signal.LOW)
    in3.set_signal(Signal.HIGH)
    in4.set_signal(Signal.LOW)
    clk.set_signal(Signal.LOW)
    rst.set_signal(Signal.HIGH)
    connected_circuit.evaluate()

    in1.set_signal(Signal.LOW)
    in2.set_signal(Signal.LOW)
    in3.set_signal(Signal.HIGH)
    in4.set_signal(Signal.LOW)
    clk.set_signal(Signal.HIGH)
    rst.set_signal(Signal.HIGH)
    connected_circuit.evaluate()

    assert out.signal == Signal.LOW
    assert out_ff.signal == Signal.HIGH


def test_export_metadata(connected_circuit: Circuit) -> None:
    path = 'tests/files/gen/circuit_md.json'
    if os.path.exists(path):
        os.remove(path)
    connected_circuit.export_metadata(path, include_empty=True)
    assert os.path.exists(path)
    with open(path) as f:
        found_data = json.loads(f.read())
    assert len(found_data) == 96  # Too much to check directly
    os.remove(path)
    connected_circuit['wrapper'].metadata.set('foo', 'bar')
    connected_circuit['test_module1'].metadata.set('foo', 'bar')
    connected_circuit['test_module1'].metadata.set('foo', 'baz', 'cat')
    connected_circuit['test_module1'].ports['in1'][0].metadata.set('foo', 'bar')
    connected_circuit['test_module1'].wires['in4'].metadata.set('foo', 'baz', 'cat')
    connected_circuit.export_metadata(path)
    target_data2: METADATA_DICT = {
        'test_module1': {'general': {'foo': 'bar'}, 'cat': {'foo': 'baz'}},
        'test_module1.in1.0': {'general': {'foo': 'bar'}},
        'test_module1.in4': {'cat': {'foo': 'baz'}},
        'wrapper': {'general': {'foo': 'bar'}},
    }
    with open(path) as f:
        found_data = json.loads(f.read())
    assert found_data == target_data2

    connected_circuit.export_metadata(path, sort_by='category')
    target_data3: METADATA_DICT = {
        'general': {
            'test_module1': {'foo': 'bar'},
            'test_module1.in1.0': {'foo': 'bar'},
            'wrapper': {'foo': 'bar'},
        },
        'cat': {
            'test_module1': {'foo': 'baz'},
            'test_module1.in4': {'foo': 'baz'},
        },
    }
    with open(path) as f:
        found_data = json.loads(f.read())
    assert found_data == target_data3
    os.remove(path)

    connected_circuit.export_metadata(Path(path), sort_by='category', filter=lambda cat, md: 'foo' in md and md['foo'] == 'bar')
    target_data4: METADATA_DICT = {'general': {'test_module1': {'foo': 'bar'}, 'test_module1.in1.0': {'foo': 'bar'}, 'wrapper': {'foo': 'bar'}}}
    with open(path) as f:
        found_data = json.loads(f.read())
    assert found_data == target_data4
    os.remove(path)


def test_read() -> None:
    with pytest.raises(YosysError):
        Circuit.read([])

    c = Circuit.read([Path('tests/files/simpleAdder.v')], circuit_name='AAA', verbose=True)
    assert c.top_name == 'simpleAdder'
    assert c.name == 'AAA'

    c2 = Circuit.read(ReadConfig(files=[Path('tests/files/simpleAdder.v')]), circuit_name='AAA')
    assert c == c2


if __name__ == '__main__':
    file_name = os.path.basename(__file__)
    pytest.main(args=['-k', file_name])
