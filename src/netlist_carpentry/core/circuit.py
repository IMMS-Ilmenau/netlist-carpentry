"""Base module for the `Circuit` class."""

from __future__ import annotations

import json
import subprocess
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Callable, DefaultDict, Dict, Iterator, List, Literal, Optional, Union, overload

from pydantic import BaseModel, NonNegativeInt

from netlist_carpentry import Signal
from netlist_carpentry.core.enums.element_type import EType
from netlist_carpentry.core.exceptions import ObjectNotFoundError, PathResolutionError, SignalAssignmentError
from netlist_carpentry.core.netlist_elements.element_path import (
    T_PATH_TYPES,
    ElementPath,
    InstancePath,
    ModulePath,
    PortPath,
    PortSegmentPath,
    WirePath,
    WireSegmentPath,
)
from netlist_carpentry.core.netlist_elements.instance import Instance
from netlist_carpentry.core.netlist_elements.mixins.metadata import METADATA_DICT, NESTED_DICT
from netlist_carpentry.core.netlist_elements.mixins.module_base import T_MODULE_PARTS
from netlist_carpentry.core.netlist_elements.module import Module
from netlist_carpentry.core.netlist_elements.netlist_element import NetlistElement
from netlist_carpentry.core.netlist_elements.port import Port
from netlist_carpentry.core.netlist_elements.port_segment import PortSegment
from netlist_carpentry.core.netlist_elements.segment_base import _Segment
from netlist_carpentry.core.netlist_elements.wire import Wire
from netlist_carpentry.core.netlist_elements.wire_segment import WireSegment
from netlist_carpentry.core.protocols.signals import LogicLevel
from netlist_carpentry.core.types import IndexedSet
from netlist_carpentry.scripts.equivalence_checking import run_eqy
from netlist_carpentry.utils.custom_dict import CustomDict
from netlist_carpentry.utils.log import LOG

ModuleName = str
InstanceType = str
VerilogPath = str

if TYPE_CHECKING:
    from netlist_carpentry.io.read.yosys import ReadConfig
    from netlist_carpentry.routines.check.report import CheckReport


class Circuit(BaseModel):
    """
    Represents a circuit, which is a collection of modules.

    A circuit consists of one or more modules. All modules are uniquely identified by their names,
    which are stired as keys in a dictionary, where their values are the corresponding Module objects.
    Each module can be part of other modules in the form of instatiations as submodules within a module.
    Furthermore, each circuit can have an associated top-level module, indicating the hierarchical entry point of the circuit.
    """

    name: str
    """The name of the circuit."""
    _modules = CustomDict[ModuleName, Module]()
    """A dictionary mapping module names to Module objects."""
    _top_name: ModuleName = ''
    """The name of the top-level module in the circuit."""
    _creator: str = ''
    """The name of the circuit's creator."""

    _instances: DefaultDict[InstanceType, IndexedSet[InstancePath]] = defaultdict(IndexedSet)

    @property
    def modules(self) -> CustomDict[ModuleName, Module]:
        """
        Returns the dictionary of modules in the circuit.

        Returns:
            Dict[MODULE_NAME, Module]: The dictionary of modules, where the key is the module name and the value is a Module object.
        """
        return self._modules

    @property
    def module_count(self) -> NonNegativeInt:
        """The number of modules in the circuit."""
        return len(self)

    @property
    def top_name(self) -> ModuleName:
        """The name of the top-level module in the circuit."""
        return self._top_name

    @property
    def top(self) -> Module:
        """The top-level module in the circuit."""
        if self.has_top:
            return self[self.top_name]
        raise ObjectNotFoundError(f"No top module found! Name of top module is currently set to '{self.top_name}'!")

    @property
    def has_top(self) -> bool:
        """True, if this circuit has a top-level module. False otherwise."""
        return self.top_name in self.modules

    @property
    def creator(self) -> str:
        """The name of the circuit's creator."""
        return self._creator

    @creator.setter
    def creator(self, new_creator: str) -> None:
        """Sets the name of the circuit's creator."""
        self._creator = new_creator

    @property
    def instances(self) -> DefaultDict[InstanceType, IndexedSet[InstancePath]]:
        """A dictionary containing the names of all modules (and primitive gates) as keys,
        and a list of paths to corresponding module instances throughout the circuit.

        This dictionary maps instance types to instance paths (i.e. to instances with the given type) throughout the circuit.
        """
        return self._instances

    def __getitem__(self, key: str) -> Module:
        """Returns a module from the circuit that has the given name."""
        if key in self.modules:
            return self.modules[key]
        raise ObjectNotFoundError(f'No module {key} exists in this circuit!')

    def __contains__(self, key: Union[str, Module]) -> bool:
        """Implements `module_name in circuit`."""
        return key in self.modules if isinstance(key, str) else key.name in self.modules

    def __len__(self) -> int:
        """The size of the circuit, which is the number of modules in the circuit."""
        return len(self.modules)

    def __iter__(self) -> Iterator[Module]:  # type: ignore[override]
        """Iterator over the modules in the circuit."""
        return iter(self.modules.values())

    @property
    def first(self) -> Module:
        """
        Returns the first module in the circuit.

        Useful for circuits that only contain a single module.

        Raises:
            IndexError: If the circuit does not have any modules, so no first module exists.
        """
        first = self.get_module_at_idx(0)
        if first is not None:
            return first
        raise IndexError(f'No defined first module: Circuit {self.name} does not have any modules!')

    def add_module(self, module: Module, fetch_existing: bool = False) -> Module:
        """
        Adds a module to the circuit.

        Raises an IdentifierConflictError if a module with the same name already exists.

        Args:
            module (Module): The module to add.
            fetch_existing (bool, optional): Whether to fetch an existing module if an identical module exists already.
                Only has an effect if the exact same module is given twice.

        Returns:
            Module: The module that was added.

        Example:
            ```python
            >>> circuit = Circuit(name='c')
            >>> module = Module(name='m')
            >>> circuit.modules
            {}
            >>> circuit.add_module(module)  # Adds and returns the module
            Module(m)
            >>> circuit.modules
            {'m': Module(m)}

            ```
        """
        module._circuit = self
        self._add_module_instances(module)
        if module.name in self and self[module.name] == module and fetch_existing:
            return module
        return self.modules.add(module.name, module)

    def _add_module_instances(self, module: Module) -> None:
        """Updates the `instances` dictionary for all instances within the given module.

        Args:
            module (Module): The module of which each instance should be updated in the `instances` dictionary.
        """
        for instance in module.instances.values():
            self.update_instance(instance)

    def add_from_circuit(self, other_circuit: Union[VerilogPath, Circuit]) -> Dict[ModuleName, Module]:
        """
        Adds all modules from a given circuit to this circuit.

        The modules are not copied in the sense that new objects are created.
        The objects are added by reference, meaning that if a module in one circuit is changed,
        it will also change in the other circuit.

        Args:
            other_circuit (Union[VerilogPath, Circuit]): The circuit of which the modules should be added.
                Can also be a path to a Verilog file containing the other circuit.

        Returns:
            Dict[ModuleName, Module]: A dict of all module names and modules from the given circuit that were added to this circuit.

        Example:
            ```python
            >>> c1 = Circuit(name='c1')
            >>> c1.create_module('m1')
            Module(m1)
            >>> c1.modules
            {'m1': Module(m1)}
            >>> c2 = Circuit(name='c2')
            >>> c2.create_module('m2')
            Module(m2)
            >>> c2.modules
            {'m2': Module(m2)}
            >>> c1.add_from_circuit(c2)
            {'m2': Module(m2)}
            >>> c1.modules
            {'m1': Module(m1), 'm2': Module(m2)}

            >>> c1.add_from_circuit(c2)  # Module 'm2' already exists
            Traceback (most recent call last):
                ...
            netlist_carpentry.core.exceptions.IdentifierConflictError: An object m2 already exists!

            ```
        """
        from netlist_carpentry import read

        if isinstance(other_circuit, str):
            other_circuit = read(other_circuit)
        for m in other_circuit:
            self.add_module(m)
        return other_circuit.modules

    def create_module(self, name: ModuleName) -> Module:
        """
        Creates a new module with the given name and adds it to the circuit.

        Args:
            name (ModuleName): The name of the module to create.

        Returns:
            Module: The module that was created and added to this circuit.

        Example:
            ```python
            >>> circuit = Circuit(name='c')
            >>> circuit.modules
            {}
            >>> circuit.create_module('m')
            Module(m)
            >>> circuit.modules
            {'m': Module(m)}

            ```
        """
        return self.add_module(Module(name=name))

    def copy_module(self, old_module: Union[ModuleName, Module], new_name: ModuleName) -> Module:
        """Duplicates the given module, and the new instance receives the given name.

        If `old_module` is a string, a module with this name must exist in this circuit.
        This module is then copied, and receives the given name `new_name` to distinguish it
        from the original module.

        Args:
            old_module (Union[ModuleName, Module]): The original module to copy. Can be a string, in which case
                a module with this exact name must exist within this circuit
            new_name (ModuleName): The new name of the freshly created module copy.

        Raises:
            ObjectNotFoundError: If a string is given and no module with such name exists in this circuit.

        Returns:
            Module: The newly created module copy.
        """
        if isinstance(old_module, str):
            if old_module in self.modules:
                old_module = self[old_module]
            else:
                raise ObjectNotFoundError(f'No module {old_module} exists in circuit {self.name}!')
        new_module = self.create_module(new_name)
        new_module.parameters = old_module.parameters.model_copy()
        new_module.metadata = deepcopy(old_module.metadata)
        for wire in old_module.wires.values():
            new_module.create_wire(wire.name, wire.width, offset=wire.offset or 0)
        for port in old_module.ports.values():
            p = new_module.create_port(port.name, port.direction, port.width, port.offset or 0)
            for idx, ws_path in port.connected_wire_segments.items():
                new_module.connect(ws_path.replace(old_module.name, new_name), p[idx])
        for instance in old_module.instances.values():
            idef = instance.module_definition if instance.module_definition is not None else instance.__class__
            new_inst = new_module.create_instance(idef, instance.name, instance.parameters)
            for pname, con_dict in instance.connections.items():
                new_inst.disconnect(pname)
                for idx, ws_path in con_dict.items():
                    new_module.connect(ws_path.replace(old_module.name, new_name), new_inst.ports[pname][idx])
        return new_module

    def remove_module(self, module: Union[ModuleName, Module]) -> None:
        """
        Removes a module from the circuit.

        Args:
            module (Union[ModuleName, Module]): The name of the module (or the module object) to remove.

        Raises:
            ObjectNotFoundError: If no such module exists in this circuit.

        Example:
            ```python
            >>> circuit = Circuit(name='c')
            >>> circuit.create_module('m')
            Module(m)
            >>> circuit.modules
            {'m': Module(m)}
            >>> circuit.remove_module('m') # Either module name or module object
            >>> circuit.modules
            {}
            >>> circuit.remove_module('m')
            Traceback (most recent call last):
                ...
            netlist_carpentry.core.exceptions.ObjectNotFoundError: Unable to remove module m: No such module found!

            ```
        """
        if isinstance(module, Module):
            module = module.name
        if module == self.top_name:
            LOG.warn(f"Removing top module '{module}'! Set a new top module using Circuit.set_top(), otherwise hierarchy cannot be determined!")
            self.set_top(None)
        if module not in self.modules:
            raise ObjectNotFoundError(f'Unable to remove module {module}: No such module found!')
        self._remove_module_instances(module)
        self.modules.remove(module)

    def _remove_module_instances(self, module_name: str) -> None:
        """Removes references to the given module as well as instances of the module.

        Removes all references to the module from the `instances` dictionary.
        Also removes all instances inside the module from the `instances` dictionary,
        since these references will cease to exist, when the module is removed.

        Args:
            module_name (str): The module for which all references should be removed.
        """
        if module_name in self.instances:
            self.instances.pop(module_name)
        module = self[module_name]
        for instance in module.instances.values():
            if instance.instance_type in self.instances:
                self.instances[instance.instance_type].remove(instance.path)

    def get_module(self, module_name: ModuleName) -> Optional[Module]:
        """
        Gets a module from the circuit.

        Args:
            module_name (ModuleName): The name of the module to get.

        Returns:
            Optional[Module]: The module with the given name, if it exists.

        Example:
            ```python
            >>> circuit = Circuit(name='c')
            >>> circuit.create_module('m')
            Module(m)
            >>> circuit.get_module('m')
            Module(m)
            >>> circuit.get_module('nonexisting_module')  # Returns None

            ```
        """
        return self.modules.get(module_name, None)

    def get_module_at_idx(self, index: NonNegativeInt) -> Optional[Module]:
        """
        Returns the module with the given index.

        Internally, the modules are stored in a dictionary, so there is no forced order.
        Therefore, this function enumerates the modules based on the order in the dictionary and returns
        the module at the given index.
        If there is no module at the given index (i.e. the index is out of bounds), returns None.

        Args:
           index (NonNegativeInt): The index of the module to return.

        Returns:
            Optional[Module]: The module at the given index, or None if the circuit has less modules than the given index.
        """
        return next((m for i, m in enumerate(self) if i == index), None)

    def set_top(self, module: Union[ModuleName, Module, None]) -> None:
        """
        Sets the name of the top-level module in the circuit.

        Set `module=None` to remove the current top module selection, and no module will be top module.

        Args:
            module (Union[ModuleName, Module, None]): The name of the new top-level module in the circuit, or the Module object itself.
                Passing `None` will just remove the current top module selection, and no module will be top module.

        Raises:
            ObjectNotFoundError: If no module exists with the given name.

        Example:
            ```python
            >>> circuit = Circuit(name='c')
            >>> circuit.create_module('m')
            Module(m)
            >>> circuit.set_top('m')
            >>> circuit.top
            Module(m)
            >>> circuit.set_top('nonexisting_module')
            Traceback (most recent call last):
                ...
            netlist_carpentry.core.exceptions.ObjectNotFoundError: Cannot set top module: No module with name "nonexisting_module" exists in the circuit!

            ```
        """
        if isinstance(module, Module):
            module = module.name
        if module is None:
            self._top_name = ''
        elif module in self.modules:
            self._top_name = module
        else:
            raise ObjectNotFoundError(f'Cannot set top module: No module with name "{module}" exists in the circuit!')

    @overload
    def get_from_path(self, path: str) -> NetlistElement: ...
    @overload
    def get_from_path(self, path: InstancePath) -> Instance: ...
    @overload
    def get_from_path(self, path: PortPath) -> Port[Union[Module, Instance]]: ...
    @overload
    def get_from_path(self, path: PortSegmentPath) -> PortSegment: ...
    @overload
    def get_from_path(self, path: WirePath) -> Wire: ...
    @overload
    def get_from_path(self, path: WireSegmentPath) -> WireSegment: ...
    @overload
    def get_from_path(self, path: ElementPath) -> NetlistElement: ...

    def get_from_path(self, path: Union[str, T_PATH_TYPES]) -> Union[NetlistElement, T_MODULE_PARTS]:
        """
        Retrieves an element from the circuit based on a given ElementPath.

        The element can be of any type, including ports, wires or instances.
        This method tries to recursively break down the path to find the desired object.
        Given a path `module.inst1.inst2`, this method will return the instance `inst2`
        of the instance `inst1` inside the module `module`.
        Here, it is important that the type of the ElementPath is specified correctly.
        For the given example path, the type must be EType.INSTANCE, otherwise this method will
        be unable to find the instance.

        Args:
           path (ElementPath): A certain ElementPath that points to an element within the circuit.

        Returns:
           NetlistElement: The object corresponding to the path.

        Raises:
            PathResolutionError: If the given path could not be resolved to an object,
                either because the path is malformed, or no associated object exists.

        Example:
            ```python
            >>> circuit = Circuit(name='c')
            >>> m = circuit.create_module('m')
            >>> p = m.create_port('p', 'input', width=8)
            >>> p_path = 'm.p'
            >>> ps_path = 'm.p.7'  # Highest index of port p
            >>> circuit.get_from_path(p_path)
            Port(input p, 8 bit)
            >>> circuit.get_from_path(ps_path)
            PortSegment(m.p.7, Signal:x)
            >>> circuit.get_from_path('invalid.path')
            Traceback (most recent call last):
                ...
            netlist_carpentry.core.exceptions.PathResolutionError: Cannot resolve path invalid.path: No module found with name invalid in circuit c!

            ```
        """
        if isinstance(path, str):
            path = self.get_path_from_str(path)
        if isinstance(path, ElementPath):
            return self._get_from_path(path)
        raise PathResolutionError(f'Did not find object associated with path {path}!')

    def _get_from_path(self, path: ElementPath) -> NetlistElement:
        # Heuristic: 1st element is a module name
        # Last element is of the type path.type
        # Recursively enter deeper layers in the hierarchy as long as there are still instances to enter
        # Otherwise try to find path target in the module at the current hierarchy layer
        if not path:
            raise PathResolutionError(f'The provided path is empty: {path}')
        path_mapping = {
            EType.UNSPECIFIED: ElementPath,
            EType.MODULE: ModulePath,
            EType.INSTANCE: InstancePath,
            EType.PORT: PortPath,
            EType.PORT_SEGMENT: PortSegmentPath,
            EType.WIRE: WirePath,
            EType.WIRE_SEGMENT: WireSegmentPath,
        }
        if path.type is EType.UNSPECIFIED:
            path = self.get_path_from_str(path.raw)
        mapping = path.type_mapping
        if isinstance(path, ModulePath):
            if len(path) != 1:
                raise PathResolutionError(f'Cannot resolve ModulePath {path.raw}: Module paths may only contain a single element!')
            return self[path.name]
        module = self[mapping[0][0]]
        instance_nr = sum(etype == EType.INSTANCE for _, etype in mapping)
        if instance_nr > 1:
            nxt_inst = mapping[1][0]
            if nxt_inst in module.instances:
                inst = module.instances[mapping[1][0]]
                raw_curr_path = '.'.join(name for name, _ in mapping[2:])
                new_path_str = f'{inst.instance_type}.{raw_curr_path}'
                path_type = path_mapping[mapping[-1][1]]
                return self.get_from_path(path_type(raw=new_path_str))
        return module.get_from_path(path)

    def get_path_from_str(self, path_str: str, sep: str = '.') -> ElementPath:
        """
        Returns an appropriate ElementPath object for a given path.

        Based on certain heuristics and the modules present in this circuit, the type of the path is assumed.
        The first element in the path is assumed to be a module, and any following element can only be an instance,
        port or wire. The actual type is retrieved by checking the instances, ports and wires of the module found
        in the first step for any matching instances. If it is a wire, it may only be followed by an integer
        indicating the corresponding segment. Analogously, if it is a port, and it is followed by an integer, the
        path points to a port segment. In case it is an instance, the path is further investigated, as an instance
        can be followed by a port in the path or another instance (if it is a submodule instance, and the path
        points to an instance within the submodule), which is then resolved recursively until the whole path
        is decoded. If no path can be retrieved, a `PathResolutionError` is raised instead.

        Args:
            path_str (str): The hierarchical path to an object of this circuit as a plain string.
            sep (str, optional): The character separating the individual hierarchical levels. Defaults to '.'.
                If the path uses a different separating character, it is replaced in the path by the '.'.
                Make sure, the '.' is not part of an element of the hierarchical path.

        Returns:
            ElementPath: An appropriate element path object from the given path based on certain heuristics.

        Example:
            ```python
            >>> circuit = Circuit(name='c')
            >>> m = circuit.create_module('m')
            >>> p = m.create_port('p', 'input', width=8)
            >>> p_path = 'm.p'
            >>> ps_path = 'm/p/7'  # Highest index of port p
            >>> circuit.get_path_from_str(p_path)
            PortPath m.p
            >>> circuit.get_path_from_str(ps_path, sep='/')
            PortSegmentPath m.p.7
            >>> circuit.get_path_from_str('invalid.path')
            Traceback (most recent call last):
                ...
            netlist_carpentry.core.exceptions.PathResolutionError: Cannot resolve path invalid.path: No module found with name invalid in circuit c!

            ```
        """
        elements = path_str.split(sep)
        path_str = '.'.join(elements)  # Replace original separator with dot for conformity
        if elements[0] not in self.modules:
            raise PathResolutionError(f'Cannot resolve path {path_str}: No module found with name {elements[0]} in circuit {self.name}!')
        if len(elements) == 1:
            return ModulePath(raw=elements[0])
        while len(elements) > 1:
            module_name = elements.pop(0)
            module = self[module_name]
            if elements[0] in module.instances:
                module_inst = module.instances[elements[0]]
                next_module_name = module_inst.instance_type
                if len(elements) > 1:
                    if next_module_name not in self.modules:
                        break
                    elements[0] = next_module_name
            else:
                break
        return self._get_path_from_str(path_str, module, elements)

    def _get_path_from_str(self, path_str: str, module: Module, processed_elements: List[str]) -> ElementPath:
        object_name = processed_elements[0]
        if object_name in module.instances:
            return self._get_path_from_str_inst(path_str, module.instances[object_name], processed_elements)
        elif object_name in module.ports:
            return self._get_path_from_str_port(path_str, module.ports[object_name], processed_elements)
        elif object_name in module.wires:
            return self._get_path_from_str_wire(path_str, module.wires[object_name], processed_elements)
        raise PathResolutionError(f'Cannot resolve path {path_str}: No object found with name {object_name} in module {module.name}!')

    def _get_path_from_str_inst(self, path_str: str, inst: Instance, processed_elements: List[str]) -> ElementPath:
        if len(processed_elements) == 1:
            return InstancePath(raw=path_str)
        if len(processed_elements) == 2 and processed_elements[1] in inst.ports:
            return PortPath(raw=path_str)
        if len(processed_elements) == 3 and processed_elements[1] in inst.ports and processed_elements[2].isnumeric():
            return PortSegmentPath(raw=path_str)
        raise PathResolutionError(f'Cannot resolve path {path_str}: The last resolved object is an instance with path {path_str}!')

    def _get_path_from_str_port(self, path_str: str, port: Port[Module], processed_elements: List[str]) -> ElementPath:
        if len(processed_elements) == 1:
            return PortPath(raw=path_str)
        elif len(processed_elements) == 2 and processed_elements[1].isnumeric() and int(processed_elements[1]) in port.segments:
            return PortSegmentPath(raw=path_str)
        raise PathResolutionError(f'Cannot resolve path {path_str}: The last resolved object is a port with path {path_str}!')

    def _get_path_from_str_wire(self, path_str: str, wire: Wire, processed_elements: List[str]) -> ElementPath:
        if len(processed_elements) == 1:
            return WirePath(raw=path_str)
        elif len(processed_elements) == 2 and processed_elements[1].isnumeric() and int(processed_elements[1]) in wire.segments.keys():
            return WireSegmentPath(raw=path_str)
        raise PathResolutionError(f'Cannot resolve path {path_str}: The last resolved object is a wire with path {path_str}!')

    def sync_instances(self) -> None:
        """
        Synchronizes the instance registry by collecting instance paths from all modules.

        This method clears the current `instances` dictionary and rebuilds it by
        iterating through all modules. This is to ensure that an up-to-date mapping exists
        of instance types to their respective hierarchical paths.

        The `Circuit.instances` dictionary is structured as:

            ```python
            {
                'instance_type': ['path/to/inst1', 'path/to/inst2', ...],
                ...
            }
            ```

        Note:
            This method has a complexity of O(N * M) where N is the number of submodules
            and M is the number of instance types per submodule.
            For large circuits, this method might thus be rather slow
            and should therefore only be used if the `instances` dict somehow got corrupted.
            For "synchronization" of single instances, use `Circuit.update_instance()` instead.
        """
        self.instances.clear()
        for m in self:
            for inst in m.instances.values():
                self.update_instance(inst)

    def update_instance(self, instance: Union[Instance, InstancePath], old_type: Optional[str] = None) -> None:
        """Updates this Circuit's instance dictionary.

        For a given Instance (or InstancePath), adds a reference to the instance's type definition.
        For an instance with path `top.submodule.inst` and type `SomeModule`, this method
        updates the Circuit's instance dictionary, such that `Circuit.instances["SomeModule]`
        now contains the path `top.submodule.inst`.

        If `old_type` is not None, the corresponding instance path entry for
        `Circuit.instances["old_type"]` is removed as well.
        For this, a matching instance path must exist in `Circuit.instances["old_type"]`!

        Args:
            instance (Union[Instance, InstancePath]): The instance (or path to an instance) to update in this Circuit.
            old_type (Optional[str], optional): A previous instance type, to delete the former reference from `Circuit.instances`,
                so that the previous reference does not point to an invalid path.
                If None, nothing is removed. Defaults to None.
        """
        # TODO not necessary anymore, since instances dictionary is now already synchronized when adding/removing modules and instances
        if isinstance(instance, InstancePath):
            instance = self.get_from_path(instance)
        if old_type is not None:
            self.instances[old_type].remove(instance.path)
            if not self.instances[old_type]:
                self.instances.pop(old_type)
        if instance.path not in self.instances[instance.instance_type]:
            self.instances[instance.instance_type].append(instance.path)

    def uniquify(self, module: Optional[Union[ModuleName, Module]] = None, *, keep_original_module: bool = False) -> Dict[InstancePath, ModuleName]:
        """Ensure that every module instance in the circuit has its own unique definition.

        When a module is instantiated many times, all instances share the same
        definition. Any modification to that definition is reflected in every
        instance, which is often undesirable.  This method creates a separate
        copy of the original module for each instance, updates the instance to
        refer to its copy, and removes the original definition if it is no
        longer used.

        Each new module definition is named ``<orig_name>_<index>``, where ``<index>`` starts at ``0`` and increments for each instance.
        The original module is removed from the circuit once it is no longer referenced by any instance.
        If ``module`` is a name that does not exist, ``ObjectNotFoundError`` is raised.

        Args:
            module (Optional[Union[ModuleName, Module]], optional): The module to uniquify.
                If a string is supplied it is treated as the module name and looked up in the circuit.
                If ``None`` the method identifies **all** modules that appear more than once in ``self.instances`` and uniquifies them.
                Defaults to ``None``.
            keep_original_module (bool, optional): Whether to keep the original module(s) that no longer are instantiated anywhere.
                If True, the original module is kept. If False, the original module and its references in `Circuit.instances` are removed.
                Defaults to False.

        Returns:
            Dict[InstancePath, ModuleName]: A dictionary mapping the module instance paths to the new module names.
                Each module name follows the schema ``<orig_name>_<index>``.
        """
        if isinstance(module, str):
            module = self[module]
        modules = [module] if module is not None else [self[mname] for mname in self.instances if len(self.instances[mname]) > 1 and mname in self]
        return self._uniquify(modules, keep_original_module)

    def _uniquify(self, modules: List[Module], keep_original_module: bool) -> Dict[InstancePath, ModuleName]:
        mapdict = {}
        for m in modules:
            idx = 0
            # Iterate over a copy to avoid modifying the list during iteration,
            # since update_instance removes paths from self.instances[m.name].
            for m_instpath in list(self.instances[m.name]):
                while f'{m.name}_{idx}' in self:
                    idx += 1
                new_inst_type = f'{m.name}_{idx}'
                self.copy_module(m.name, new_inst_type)
                inst = self.get_from_path(m_instpath)
                old_type = inst.instance_type
                inst.instance_type = new_inst_type
                self.update_instance(inst, old_type)
                mapdict[m_instpath] = new_inst_type
            if not keep_original_module:
                self.remove_module(m)
        return mapdict

    def flatten(self, skip_modules: Optional[List[str]] = None) -> None:
        """Flatten this circuit, by replacing all submodule instances by their module definition.

        Each submodule instance is removed and the content of the module definition is added to the parent module.
        The previous instance ports are thus connected directly to the instances inside the submodules.

        Args:
            skip_modules (Optional[List[str]], optional): Names of modules (i.e. the module definition name, not the instance name),
                which should not be flattened. Accordingly, every module whose name is in `skip_modules` is ignored. Defaults to None.
        """
        if skip_modules is None:
            skip_modules = []
        for m in self:
            if m.name not in skip_modules:
                LOG.info(f'Flattening {m.name}...')
                m.flatten(skip_type=skip_modules)

    def create_blackbox_modules(self) -> None:
        """Implements empty modules for all blackbox cells.

        This method iterates through all instances of this circuit and checks whether the instance is a blackbox cell.
        If the instance is a blackbox, this method creates a module with the same interface as the blackbox cell,
        i.e. the same ports, copying their direction, width and offset.
        """
        for m in list(self):
            for inst in m.instances.values():
                if inst.is_blackbox and inst.instance_type not in self:
                    m = self.create_module(inst.instance_type)
                    for pname, port in inst.ports.items():
                        m.create_port(pname, port.direction, port.width, offset=port.offset or 0)

    @overload
    def set_signal(self, path: str, signal_value: LogicLevel) -> None: ...
    @overload
    def set_signal(self, path: str, signal_value: Signal) -> None: ...

    def set_signal(self, path: str, signal_value: Union[LogicLevel, Signal]) -> None:
        """Sets the signal of the port or wire (segment) at the given path to the given new signal.

        Args:
            path (str): The path to the element, whose signal should be set.
                Must point to an element that supports signal assignment, e.g. a port, wire or a port/wire segment.
            signal_value (Union[LogicLevel, Signal]): A signal value.
                May be from the Signal enum, or the values `0` and `1` (integers),
                or the values `'0'`, `'1'`, `'x'` or `'z'` (strings).

        Raises:
            SignalAssignmentError: If an object was provided that does not support signal assignment.
        """
        element = self.get_from_path(path)
        if isinstance(signal_value, str):
            signal_value = Signal.get(signal_value)
        if isinstance(element, _Segment):
            element.set_signal(signal_value)
        elif isinstance(element, Wire) or isinstance(element, Port):
            for idx in element.segments:
                element.set_signal(signal_value, idx)
        else:
            raise SignalAssignmentError(f'Cannot set signal on element {element.name} of type {element.type}')

    def write(
        self, output_file_path: Union[str, Path], overwrite: bool = False, max_wname_length: NonNegativeInt = 0, save_instance_names: bool = False
    ) -> None:
        """
        Writes a Verilog file for this circuit to the given location.

        If the output file already exists and overwrite is False, it will raise an error.

        Args:
            output_file_path (Union[str, Path]): The path to write the Verilog representation of the circuit to.
            overwrite (bool): Whether to overwrite a file if it already exists. Defaults to False.
            max_wname_length (NonNegativeInt, optional): The max wire length before the wire name gets shortened into
                `_net0_`, `_net1_`. Defaults to 0, which disables the obfuscation.
            save_instance_names (bool, optional): Whether to add the instance name and type. If True, primitives will
                look like `assign a = b & c; // AndGate myAndGate`. Defaults to False.
        """
        from netlist_carpentry import write

        output_path = Path(output_file_path)
        write(self, output_path, overwrite, max_wname_length, save_instance_names)

    @overload
    def prove_equivalence(
        self,
        gold_design: List[str],
        out_dir: Union[Path, str],
        eqy_script_path: Union[Path, str] = '',
        gold_top_module: str = '',
        quiet: bool = False,
    ) -> subprocess.Popen[str]: ...
    @overload
    def prove_equivalence(
        self,
        gold_design: 'Circuit',
        out_dir: Union[Path, str],
        eqy_script_path: Union[Path, str] = '',
        gold_top_module: str = '',
        quiet: bool = False,
    ) -> subprocess.Popen[str]: ...

    def prove_equivalence(
        self,
        gold_design: Union[List[str], 'Circuit'],
        out_dir: Union[Path, str],
        eqy_script_path: Union[Path, str] = '',
        gold_top_module: str = '',
        quiet: bool = False,
    ) -> subprocess.Popen[str]:
        """
        Proves equivalence of the circuit against a set of gold Verilog files.

        In the context of comparing two digital designs, `gold` is used to describe a reference design or implementation
        that is considered to be correct or the "golden reference".
        The complementary design (i.e. the optimized, modified or synthesized design) is refered to as `gate` design,
        as it is often a gate-level implementation of the previously designed circuit.
        This function compares the gate design with the gold Verilog files to ensure that they are equivalent using Yosys EQY.

        Args:
            gold_design (Union[List[str], Circuit]): A list of paths to the gold Verilog files.
                Alternatively, another Circuit object can be provided, which is then used for comparison.
                In this case, the Circuit object is first converted back to Verilog and then the equivalence check is executed.
            out_dir (Union[Path, str]): The directory to write the output files to.
            eqy_script_path (str, optional): The path to the eqy script. If not provided, an eqy script will be generated. Defaults to ''.
            gold_top_module (str, optional): The name of the top module in the gold Verilog files. Defaults to '',
                in which case the top module will be inferred from this circuit object.
            quiet (bool, optional): If True, pipes all Yosys output into the subprocess.Popen object.
                If False, prints all Yosys output to the console. Defaults to False.

        Returns:
            subprocess.Popen: The result of the execution plus some metadata.
        """
        out_dir = Path(out_dir)
        if isinstance(gold_design, Circuit):
            out_file = out_dir / f'{gold_design.name}_out.v'
            gold_design.write(out_file, overwrite=True)
            gold_design = [str(out_file)]
        eqy_out = out_dir / 'out'
        Path(eqy_out).mkdir(parents=True, exist_ok=True)
        if not eqy_script_path:
            eqy_script_path = out_dir / 'script.eqy'
        output_vfile = out_dir / f'{self.name}_out.v'
        self.write(output_vfile, overwrite=True)
        if not gold_top_module:
            LOG.warn(f'No gold top name specified! Assuming same top module as in gate circuit ({self.top_name})...')
            gold_top_module = self.top_name
        return run_eqy(
            gold_design,
            [str(output_vfile)],
            gold_top_module,
            self.top_name,
            script_path=str(eqy_script_path),
            output_path=str(eqy_out),
            overwrite=True,
            quiet=quiet,
        )

    def optimize(self) -> bool:
        """
        Optimizes the circuit by applying optimizations to each module.

        Also removes modules that are never instantiated and thus considered unused.

        Returns:
            bool: True if at least one optimization was applied to at least one module. False otherwise.
        """
        from netlist_carpentry.routines.opt import clean_circuit, opt_chains

        any_optimized = False
        for m in self:
            LOG.info(f'Optimizing module {m.name}...')
            any_optimized |= m.optimize()
        any_optimized |= bool(opt_chains(self).total_chains_replaced)
        any_optimized |= clean_circuit(self)
        return any_optimized

    def check(self) -> CheckReport:
        """Checks the circuit for issues.

        Returns:
            CheckReport: A report with all found issues.
                bool(CheckReport) returns True if there are issues, and False otherwise.
        """
        from netlist_carpentry.routines.check import CheckReport

        report = CheckReport({}, {})
        for m in self:
            report.update(m.check())
        return report

    def evaluate(self) -> None:
        """
        Evaluates the circuit's signal states.

        This method evaluates all signals in the top module and all modules that are part of it, in a top-down manner.
        At the end of the evaluation process, each signal present at the beginning was propagated forward.
        Wherever possible, the state of each instance and wire has been evaluated based on the current input signals.
        """
        self.top.evaluate()

    def export_metadata(
        self,
        path: Union[str, Path],
        include_empty: bool = False,
        sort_by: Literal['path', 'category'] = 'path',
        filter: Callable[[str, NESTED_DICT], bool] = lambda cat, md: True,
    ) -> None:
        """Writes all metadata from this circuit to a JSON file at the given path.

        Args:
            path (Union[str, Path]): The path to the JSON file to include the metadata.
            include_empty (bool, optional): Whether to include empty subdictionaries
                (e.g. if an instance does not have metadata). Defaults to False.
            sort_by (Literal[&#39;path&#39;, &#39;category&#39;], optional): Whether to sort the metadata by the element's path
                or by category. Defaults to 'path'.
            filter (Callable[[str, NESTED_DICT], bool], optional): A filter function that is forwarded to `Module.normalize_metadata`
                for each module of this circuit. Defaults to a lambda that always returns True (i.e. no filtering).
        """
        if isinstance(path, str):
            path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        md_dict: METADATA_DICT = {}
        for module in self:
            md_module = module.normalize_metadata(include_empty=include_empty, sort_by=sort_by, filter=filter)
            for cat, val in md_module.items():
                if cat in md_dict:
                    md_dict[cat].update(val)
                else:
                    md_dict[cat] = val
        with open(path, 'w', encoding='utf-8') as f:
            # ensure_ascii=False: special characters are displayed correctly
            f.write(json.dumps(md_dict, indent=2, ensure_ascii=False))

    @classmethod
    def read(cls, cfg_or_files: Union[ReadConfig, List[Path]], circuit_name: Optional[str] = None, verbose: bool = False) -> 'Circuit':
        """Reads a Verilog file and converts it to a Circuit object based on the given config or the given files.

        Args:
            cfg_or_files (Union[ReadConfig, List[Path]): The ReadConfig instance that contains all necessary information to read the given RTL files.
                Alternatively, a list of paths to RTL files can be given.
            circuit_name (Optional[str], optional): A name for the circuit to read. If None, a generic name is given. Defaults to None.
            verbose (bool, optional): Whether to print Yosys feedback. Defaults to False.

        Returns:
            Circuit: The read circuit using the given ReadConfig instance.
        """
        from netlist_carpentry import read_via_cfg
        from netlist_carpentry.io.read.yosys import ReadConfig

        if isinstance(cfg_or_files, list):
            cfg_or_files = ReadConfig(files=cfg_or_files)
        return read_via_cfg(cfg_or_files, circuit_name=circuit_name, verbose=verbose)
