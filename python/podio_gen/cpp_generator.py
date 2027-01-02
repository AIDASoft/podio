#!/usr/bin/env python3
"""Podio C++ class / code generator"""

import sys
import os
from enum import IntEnum
from collections import defaultdict
from collections.abc import Mapping

from podio_schema_evolution import (
    AddedMultiRelation,
    DataModelComparator,
    SchemaEvolutionJudge,
    RootIoRule,
    RenamedDataType,
    RenamedMember,
)
from podio_gen.podio_config_reader import PodioConfigReader
from podio_gen.generator_base import ClassGeneratorBaseMixin, write_file_if_changed
from podio_gen.generator_utils import DataType, DataModelJSONEncoder, DefinitionError

REPORT_TEXT = """
  PODIO Data Model
  ================
  Used {yamlfile} to create {nclasses} classes in {installdir}/
  Read instructions in the README.md to run your first example!
"""

ARROW_PRIMITIVE_TYPES = {
    "bool": "arrow::boolean()",
    "char": "arrow::int8()",
    "short": "arrow::int16()",
    "int": "arrow::int32()",
    "long": "arrow::int64()",
    "long long": "arrow::int64()",
    "unsigned": "arrow::uint32()",
    "unsigned int": "arrow::uint32()",
    "unsigned long": "arrow::uint64()",
    "unsigned long long": "arrow::uint64()",
    "float": "arrow::float32()",
    "double": "arrow::float64()",
    "int16_t": "arrow::int16()",
    "int32_t": "arrow::int32()",
    "int64_t": "arrow::int64()",
    "uint16_t": "arrow::uint16()",
    "uint32_t": "arrow::uint32()",
    "uint64_t": "arrow::uint64()",
    "std::int16_t": "arrow::int16()",
    "std::int32_t": "arrow::int32()",
    "std::int64_t": "arrow::int64()",
    "std::uint16_t": "arrow::uint16()",
    "std::uint32_t": "arrow::uint32()",
    "std::uint64_t": "arrow::uint64()",
    "std::string": "arrow::utf8()",
}

ARROW_BUILDERS = {
    "bool": "arrow::BooleanBuilder",
    "char": "arrow::Int8Builder",
    "short": "arrow::Int16Builder",
    "int": "arrow::Int32Builder",
    "long": "arrow::Int64Builder",
    "long long": "arrow::Int64Builder",
    "unsigned": "arrow::UInt32Builder",
    "unsigned int": "arrow::UInt32Builder",
    "unsigned long": "arrow::UInt64Builder",
    "unsigned long long": "arrow::UInt64Builder",
    "float": "arrow::FloatBuilder",
    "double": "arrow::DoubleBuilder",
    "int16_t": "arrow::Int16Builder",
    "int32_t": "arrow::Int32Builder",
    "int64_t": "arrow::Int64Builder",
    "uint16_t": "arrow::UInt16Builder",
    "uint32_t": "arrow::UInt32Builder",
    "uint64_t": "arrow::UInt64Builder",
    "std::int16_t": "arrow::Int16Builder",
    "std::int32_t": "arrow::Int32Builder",
    "std::int64_t": "arrow::Int64Builder",
    "std::uint16_t": "arrow::UInt16Builder",
    "std::uint32_t": "arrow::UInt32Builder",
    "std::uint64_t": "arrow::UInt64Builder",
    "std::string": "arrow::StringBuilder",
}

ARROW_ARRAYS = {
    "bool": "arrow::BooleanArray",
    "char": "arrow::Int8Array",
    "short": "arrow::Int16Array",
    "int": "arrow::Int32Array",
    "long": "arrow::Int64Array",
    "long long": "arrow::Int64Array",
    "unsigned": "arrow::UInt32Array",
    "unsigned int": "arrow::UInt32Array",
    "unsigned long": "arrow::UInt64Array",
    "unsigned long long": "arrow::UInt64Array",
    "float": "arrow::FloatArray",
    "double": "arrow::DoubleArray",
    "int16_t": "arrow::Int16Array",
    "int32_t": "arrow::Int32Array",
    "int64_t": "arrow::Int64Array",
    "uint16_t": "arrow::UInt16Array",
    "uint32_t": "arrow::UInt32Array",
    "uint64_t": "arrow::UInt64Array",
    "std::int16_t": "arrow::Int16Array",
    "std::int32_t": "arrow::Int32Array",
    "std::int64_t": "arrow::Int64Array",
    "std::uint16_t": "arrow::UInt16Array",
    "std::uint32_t": "arrow::UInt32Array",
    "std::uint64_t": "arrow::UInt64Array",
    "std::string": "arrow::StringArray",
}


class IncludeFrom(IntEnum):
    """Enum to signify if an include is needed and from where it should come"""

    NOWHERE = 0  # No include needed
    INTERNAL = 1  # include from within the datamodel
    EXTERNAL = 2  # include from an upstream datamodel


class CPPClassGenerator(ClassGeneratorBaseMixin):
    """The c++ class / code generator for podio"""

    def __init__(  # pylint: disable=too-many-arguments
        self,
        yamlfile,
        install_dir,
        package_name,
        io_handlers,
        verbose,
        dryrun,
        upstream_edm,
        old_descriptions,
        evolution_file,
        datamodel_version=None,
    ):
        super().__init__(
            yamlfile,
            install_dir,
            package_name,
            verbose,
            dryrun,
            upstream_edm,
            datamodel_version=datamodel_version,
        )
        self.io_handlers = io_handlers

        # schema evolution specific code
        self.old_yamlfiles = old_descriptions
        self.evolution_file = evolution_file
        self.old_datamodels = {}  # version to old datamodel
        self.old_components = defaultdict(list)  # names to old component versions
        self.old_datatypes = defaultdict(list)  # names to old datatype versions
        self.changed_components = defaultdict(list)  # components that have changed at some point
        self.changed_datatypes = defaultdict(list)  # datatypes that have changed at some point
        # a map of datatypes that are used in interfaces populated by pre_process
        self.types_in_interfaces = {}

    def pre_process(self):
        """The necessary specific pre-processing for cpp code generation"""
        self._pre_process_schema_evolution()
        self.types_in_interfaces = self._invert_interfaces()

        return {}

    def post_process(self, datamodel):
        """Do the cpp specific post processing"""
        self._write_edm_def_file()

        if "ROOT" in self.io_handlers:
            self._create_selection_xml()

        if "ARROW" in self.io_handlers:
            self._write_arrow_mapper_header(datamodel)

        if the_links := datamodel["links"]:
            self._write_links_registration_file(the_links)
        self._write_all_collections_header()
        self._write_cmake_lists_file()

    def do_process_component(self, name, component):
        """Handle everything cpp specific after the common processing of a component"""
        return self._generate_component_code(component, self.old_components.get(name, []))

    def do_process_datatype(self, name, datatype):
        """Do the cpp specific processing of a datatype"""
        data_includes = set(self._get_member_includes(datatype["Members"]))
        datatype["using_interface_types"] = self.types_in_interfaces.get(name, [])

        # Add old versions for schema evolution
        old_versions = self.old_datatypes.get(name, [])
        datatype["old_versions"] = old_versions
        for old_dt in old_versions:
            data_includes.update(self._get_member_includes(old_dt["definition"]["Members"]))
        datatype["absent_relations"] = self._get_absent_relations(name, datatype)

        datatype["includes_data"] = self._sort_includes(data_includes)
        self._preprocess_for_class(datatype)
        self._preprocess_for_obj(datatype)
        self._preprocess_for_collection(datatype)

        self._fill_templates("Data", datatype)
        self._fill_templates("Object", datatype)
        self._fill_templates("MutableObject", datatype)
        self._fill_templates("Obj", datatype)
        self._fill_templates("Collection", datatype)
        self._fill_templates("CollectionData", datatype)

        if "SIO" in self.io_handlers:
            self._fill_templates("SIOBlock", datatype)

        return datatype

    def _write_arrow_mapper_header(self, datamodel):
        """A generated helper that exposes the datamodel as an Arrow schema"""
        datatypes = []
        for datatype in datamodel["datatypes"]:
            datatype["arrow_fields"] = self._arrow_fields(datatype)
            datatype["arrow_metadata"] = self._get_arrow_metadata(datatype)
            datatypes.append(datatype)

        data = {
            "package_name": self.package_name,
            "schema_version": self.datamodel.schema_version,
            "datatypes": datatypes,
            "links": datamodel.get("links", []),
            "incfolder": self.incfolder,
        }
        self._write_file(
            "ArrowMapper.cc",
            self._eval_template("ArrowMapper.cc.jinja2", data),
        )

    def _arrow_fields(self, datatype):
        """Create Arrow field expressions for the members and relations of a datatype"""
        fields = []
        fields.extend(
            self._arrow_field(member.name, self._arrow_type(member))
            for member in datatype["Members"]
        )
        fields.extend(
            self._arrow_field(member.name, f"arrow::list({self._arrow_type(member)})")
            for member in datatype["VectorMembers"]
        )
        fields.extend(
            self._arrow_field(relation.name, "podio::objectRefType()")
            for relation in datatype["OneToOneRelations"]
        )
        fields.extend(
            self._arrow_field(relation.name, "arrow::list(podio::objectRefType())")
            for relation in datatype["OneToManyRelations"]
        )
        return fields

    def _get_arrow_metadata(self, datatype):
        """Get Arrow metadata mapping for a datatype."""
        return {
            "members": [self._get_member_metadata(m) for m in datatype["Members"]],
            "vector_members": [self._get_vector_metadata(m) for m in datatype["VectorMembers"]],
            "one_to_one_relations": [
                self._get_relation_metadata(r, is_mult=False)
                for r in datatype["OneToOneRelations"]
            ],
            "one_to_many_relations": [
                self._get_relation_metadata(r, is_mult=True)
                for r in datatype["OneToManyRelations"]
            ],
        }

    def _get_member_metadata(self, member):
        """Get Arrow metadata mapping for a member field."""
        meta = {
            "name": member.name,
            "getter": member.getter_name(self.get_syntax),
            "is_array": member.is_array,
            "full_type": member.full_type,
        }
        if member.is_array:
            meta["array_size"] = member.array_size
            meta["array_type"] = member.array_type
            if member.array_type in ARROW_PRIMITIVE_TYPES:
                meta["value_builder"] = {
                    "builder_type": ARROW_BUILDERS[member.array_type],
                    "arrow_array_type": ARROW_ARRAYS[member.array_type],
                    "is_primitive": True,
                    "full_type": member.array_type,
                }
            else:
                comp_name = member.array_type.removeprefix("::")
                comp = self.datamodel.components.get(comp_name) or (
                    self.upstream_edm.components.get(comp_name) if self.upstream_edm else None
                )
                meta["value_builder"] = {
                    "builder_type": "arrow::StructBuilder",
                    "arrow_array_type": "arrow::StructArray",
                    "is_struct": True,
                    "children": [
                        self._get_member_metadata(sub_mem) for sub_mem in comp["Members"]
                    ],
                    "full_type": member.array_type,
                }
            return meta

        comp_name = member.full_type.removeprefix("::")
        comp = self.datamodel.components.get(comp_name) or (
            self.upstream_edm.components.get(comp_name) if self.upstream_edm else None
        )
        if comp:
            meta["builder_type"] = "arrow::StructBuilder"
            meta["arrow_array_type"] = "arrow::StructArray"
            meta["is_struct"] = True
            meta["children"] = [self._get_member_metadata(sub_mem) for sub_mem in comp["Members"]]
        else:
            meta["builder_type"] = ARROW_BUILDERS.get(member.full_type)
            meta["arrow_array_type"] = ARROW_ARRAYS.get(member.full_type)
            meta["is_primitive"] = True
        return meta

    def _get_vector_metadata(self, member):
        """Get Arrow metadata mapping for a vector member field."""
        meta = {
            "name": member.name,
            "getter": member.getter_name(self.get_syntax),
            "full_type": member.full_type,
        }
        if member.full_type in ARROW_PRIMITIVE_TYPES:
            meta["value_builder"] = {
                "builder_type": ARROW_BUILDERS[member.full_type],
                "arrow_array_type": ARROW_ARRAYS[member.full_type],
                "is_primitive": True,
                "full_type": member.full_type,
            }
        else:
            comp_name = member.full_type.removeprefix("::")
            comp = self.datamodel.components.get(comp_name) or (
                self.upstream_edm.components.get(comp_name) if self.upstream_edm else None
            )
            meta["value_builder"] = {
                "builder_type": "arrow::StructBuilder",
                "arrow_array_type": "arrow::StructArray",
                "is_struct": True,
                "children": [self._get_member_metadata(sub_mem) for sub_mem in comp["Members"]],
                "full_type": member.full_type,
            }
        return meta

    def _get_relation_metadata(self, relation, is_mult):
        """Get Arrow metadata mapping for a relation field."""
        return {
            "name": relation.name,
            "getter": relation.getter_name(self.get_syntax),
            "is_mult": is_mult,
        }

    def _arrow_field(self, name, type_expr, nullable=False):
        """Create a C++ arrow::field expression"""
        nullable_arg = "" if nullable else ", false"
        return f'arrow::field("{name}", {type_expr}{nullable_arg})'

    def _arrow_type(self, member):
        """Map a parsed podio member to an Arrow C++ DataType expression"""
        if member.is_array:
            value_type = self._arrow_type_from_name(member.array_type)
            return f"arrow::fixed_size_list({value_type}, {member.array_size})"

        return self._arrow_type_from_name(member.full_type)

    def _arrow_type_from_name(self, type_name):
        """Map a C++ type name from the datamodel to an Arrow C++ DataType expression"""
        type_name = type_name.removeprefix("::")
        if type_name in ARROW_PRIMITIVE_TYPES:
            return ARROW_PRIMITIVE_TYPES[type_name]

        if type_name in self.datamodel.components:
            return self._arrow_struct_type(self.datamodel.components[type_name]["Members"])

        if self.upstream_edm and type_name in self.upstream_edm.components:
            return self._arrow_struct_type(self.upstream_edm.components[type_name]["Members"])

        raise DefinitionError(f"Cannot map '{type_name}' to an Arrow type")

    def _arrow_struct_type(self, members):
        """Create an Arrow struct expression for a component definition"""
        fields = [self._arrow_field(member.name, self._arrow_type(member)) for member in members]
        return "arrow::struct_({" + ", ".join(fields) + "})"

    def do_process_interface(self, _, interface):
        """Process an interface definition and generate the necessary code"""
        # The types used by the members have to be complete before the interface
        includes = self._get_member_includes(interface["Members"])
        includes_end, circular_types = [], []
        fwd_declarations = defaultdict(list)
        for if_type in interface["Types"]:
            include_from = self._needs_include(if_type.full_type)
            if self._leads_to(if_type.full_type, interface["class"].full_type):
                # The Collection header needs the complete interface, so it can't
                # be included here. The handles only need a declaration of it
                circular_types.append(if_type)
                for name in (if_type.bare_type, f"Mutable{if_type.bare_type}"):
                    fwd_declarations[if_type.namespace].append(name)
                    includes_end.append(self._build_include_for_class(name, include_from))
            else:
                includes.append(
                    self._build_include_for_class(f"{if_type.bare_type}Collection", include_from)
                )

        interface["include_types"] = includes
        interface["include_types_end"] = includes_end
        interface["circular_types"] = circular_types
        interface["forward_declarations"] = fwd_declarations
        interface["mutable_types"] = [
            f"{'::' + t.namespace + '::' if t.namespace else ''}Mutable{t.bare_type}"
            for t in interface["Types"]
        ]

        self._fill_templates("Interface", interface)
        return interface

    def do_process_link(self, _, link):
        """Process a link definition and generate the necessary code"""
        link["include_types"] = []
        for rel in ("From", "To"):
            rel_type = link[rel]
            include_header = f"{rel_type.bare_type}Collection"
            if self._is_in(rel_type.full_type, "interfaces"):
                # Interfaces do not have a Collection header
                include_header = rel_type.bare_type
                # and only include the ones that do not lead back to them
                for if_type in self._get_definition(rel_type.full_type, "interfaces")["Types"]:
                    if self._leads_to(if_type.full_type, rel_type.full_type):
                        link["include_types"].append(
                            self._build_include_for_class(
                                f"{if_type.bare_type}Collection",
                                self._needs_include(if_type.full_type),
                            )
                        )
            link["include_types"].append(
                self._build_include_for_class(
                    include_header, self._needs_include(rel_type.full_type)
                )
            )
        self._fill_templates("LinkCollection", link)
        return link

    def print_report(self):
        """Print a summary report about the generated code"""
        if not self.verbose:
            return
        nclasses = 5 * len(self.datamodel.datatypes) + len(self.datamodel.components)
        text = REPORT_TEXT.format(
            yamlfile=self.yamlfile, nclasses=nclasses, installdir=self.install_dir
        )

        for summaryline in text.splitlines():
            print(summaryline)
        print()

    def _get_definition(self, classname, category):
        """Get a definition from this datamodel or the upstream one (None if unknown)"""
        definition = getattr(self.datamodel, category).get(classname)
        if definition is None and self.upstream_edm:
            definition = getattr(self.upstream_edm, category).get(classname)
        return definition

    def _leads_to(self, start, target, one_to_one=True):
        """Check whether following relations and interfaced types from start leads to target"""
        to_visit, visited = [start], set()
        while to_visit:
            name = to_visit.pop()
            if name == target:
                return True
            if name in visited:
                continue
            visited.add(name)

            if interface := self._get_definition(name, "interfaces"):
                to_visit.extend(t.full_type for t in interface["Types"])
            elif datatype := self._get_definition(name, "datatypes"):
                relations = datatype["OneToManyRelations"]
                if one_to_one:
                    relations = relations + datatype["OneToOneRelations"]
                to_visit.extend(r.full_type for r in relations)
        return False

    def _is_circular(self, datatype, relation):
        """Check whether the header of a OneToManyRelation to another type would
        include the header of the datatype again. OneToOneRelations don't matter for
        this, because they are only forward declared"""
        name = datatype["class"].full_type
        return relation.full_type != name and self._leads_to(
            relation.full_type, name, one_to_one=False
        )

    def _preprocess_for_class(self, datatype):
        """Do the preprocessing that is necessary for the classes and Mutable classes"""
        includes = set(datatype["includes_data"])
        includes_end = set()
        fwd_declarations = defaultdict(list)
        fwd_declarations[datatype["class"].namespace] = [
            f"{datatype['class'].bare_type}Collection"
        ]
        includes_cc = set()

        for member in datatype["Members"]:
            if self.expose_pod_members and not member.is_builtin and not member.is_array:
                member.sub_members = self.datamodel.components[member.full_type]["Members"]

        for relation in datatype["OneToOneRelations"]:
            if self._is_in(relation.full_type, "interfaces"):
                relation.interface_types = self.datamodel.interfaces[relation.full_type]["Types"]
            if self._needs_include(relation.full_type):
                fwd_declarations[relation.namespace].append(relation.bare_type)
                fwd_declarations[relation.namespace].append(f"Mutable{relation.bare_type}")
                includes_cc.add(self._build_include(relation))

        if datatype["VectorMembers"] or datatype["OneToManyRelations"]:
            includes.add("#include <vector>")
            includes.add('#include "podio/RelationRange.h"')

        for relation in datatype["OneToManyRelations"]:
            if self._is_in(relation.full_type, "interfaces"):
                relation.interface_types = self.datamodel.interfaces[relation.full_type]["Types"]
            if self._is_circular(datatype, relation):
                fwd_declarations[relation.namespace].append(relation.bare_type)
                includes_end.add(self._build_include(relation))
            elif self._needs_include(relation.full_type):
                includes.add(self._build_include(relation))

        for vectormember in datatype["VectorMembers"]:
            if vectormember.full_type in self.datamodel.components:
                includes.add(self._build_include(vectormember))

        includes.update(datatype.get("ExtraCode", {}).get("includes", "").split("\n"))
        # TODO: in principle only the mutable classes need these includes!  # pylint: disable=fixme
        includes.update(datatype.get("MutableExtraCode", {}).get("includes", "").split("\n"))

        # When we have a relation to the same type we have the header that we are
        # just generating in the includes. This would lead to a circular include, so
        # remove "ourselves" again from the necessary includes
        try:
            includes.remove(
                self._build_include_for_class(datatype["class"].bare_type, IncludeFrom.INTERNAL)
            )
        except KeyError:
            pass

        # Make sure that all using interface types are properly forward declared
        # to make it possible to declare them as friends so that they can access
        # internals more easily
        for interface in datatype["using_interface_types"]:
            if_type = DataType(interface)
            fwd_declarations[if_type.namespace].append(if_type.bare_type)

        datatype["includes"] = self._sort_includes(includes)
        datatype["includes_end"] = sorted(includes_end)
        datatype["includes_cc"] = self._sort_includes(includes_cc)
        datatype["forward_declarations"] = fwd_declarations

    def _preprocess_for_obj(self, datatype):
        """Do the preprocessing that is necessary for the Obj classes"""
        fwd_declarations = defaultdict(list)
        includes, includes_cc = set(), set()
        for relation in datatype["OneToOneRelations"]:
            if relation.full_type != datatype["class"].full_type:
                fwd_declarations[relation.namespace].append(relation.bare_type)
            includes_cc.add(self._build_include(relation))

        if datatype["VectorMembers"] or datatype["OneToManyRelations"]:
            includes.add("#include <vector>")

        for relation in datatype["VectorMembers"] + datatype["OneToManyRelations"]:
            if not relation.is_builtin:
                if relation.full_type == datatype["class"].full_type:
                    includes_cc.add(self._build_include(datatype["class"]))
                elif self._is_circular(datatype, relation):
                    fwd_declarations[relation.namespace].append(relation.bare_type)
                    includes_cc.add(self._build_include(relation))
                else:
                    includes.add(self._build_include(relation))

        datatype["forward_declarations_obj"] = fwd_declarations
        datatype["includes_obj"] = self._sort_includes(includes)
        datatype["includes_cc_obj"] = self._sort_includes(includes_cc)
        non_trivial_type = (
            datatype["VectorMembers"]
            or datatype["OneToManyRelations"]
            or datatype["OneToOneRelations"]
        )
        datatype["is_trivial_type"] = not non_trivial_type

    def _preprocess_for_collection(self, datatype):
        """Do the necessary preprocessing for the collection"""
        includes_cc, includes = set(), set()

        for relation in datatype["OneToManyRelations"] + datatype["OneToOneRelations"]:
            if datatype["class"].bare_type != relation.bare_type:
                include_from = self._needs_include(relation.full_type)
                if self._is_in(relation.full_type, "interfaces"):
                    includes_cc.add(
                        self._build_include_for_class(relation.bare_type, include_from)
                    )
                    for int_type in relation.interface_types:
                        int_type_include_from = self._needs_include(int_type.full_type)
                        includes_cc.add(
                            self._build_include_for_class(
                                int_type.bare_type + "Collection", int_type_include_from
                            )
                        )
                else:
                    includes_cc.add(
                        self._build_include_for_class(
                            relation.bare_type + "Collection", include_from
                        )
                    )
                includes.add(self._build_include_for_class(relation.bare_type, include_from))

        if datatype["VectorMembers"]:
            includes_cc.add("#include <numeric>")

        datatype["includes_coll_cc"] = self._sort_includes(includes_cc)
        datatype["includes_coll_data"] = self._sort_includes(includes)

        # the ostream operator needs a bit of help from the python side in the form
        # of some pre processing but also in the form of formatting, both are done
        # here.
        # TODO: handle array members properly. These are currently ignored  # pylint: disable=fixme
        header_contents = []
        for member in datatype["Members"]:
            header = {"name": member.name}
            if member.full_type in self.datamodel.components:
                comps = [c.name for c in self.datamodel.components[member.full_type]["Members"]]
                header["components"] = comps
            header_contents.append(header)

        def ostream_collection_header(member_header, col_width=12):
            """Custom filter for the jinja2 templates to handle the ostream header that is
            printed for the collections. Need this custom filter because it is easier
            to implement the content dependent width in python than in jinja2.
            """
            if not isinstance(member_header, Mapping):
                # Assume that we have a string and format it according to the width
                return f"{{:>{col_width}}}".format(member_header)

            components = member_header.get("components", None)
            name = member_header["name"]
            if components is None:
                return f"{{:>{col_width}}}".format(name)

            n_comps = len(components)
            comp_str = f"[ {', '.join(components)}]"
            return f"{{:>{col_width * n_comps}}}".format(name + " " + comp_str)

        datatype["ostream_collection_settings"] = {"header_contents": header_contents}
        # Register the custom filter for it to become available in the templates
        self.env.filters["ostream_collection_header"] = ostream_collection_header

    def _pre_process_schema_evolution(self):
        """Identify components and datatypes that have changed across schema
        versions and do the necessary pre-processing to have information
        available later in the necessary format"""
        # If we don't have old schemas we don't have to do any of this
        if not self.old_yamlfiles:
            return

        self.old_datamodels = self._read_old_schemas()
        self._regroup_old_datamodels(self.old_datamodels)
        self._identify_dropped_components()
        self._identify_renamed_datatypes()

    def _regroup_old_datamodels(self, old_datamodels):
        """Re-organize the old schema into a structure that is easier to use.

        Create a map with the version as key and the component and datatype
        (names) as a list of dictionaries with the old definition
        """
        for version, old_model in old_datamodels.items():
            for name, comp_def in old_model.components.items():
                self.old_components[name].append({"version": version, "definition": comp_def})

            for name, datatype_def in old_model.datatypes.items():
                self.old_datatypes[name].append({"version": version, "definition": datatype_def})

    def _identify_dropped_components(self):
        """Identify components that have been dropped

        These need to be generated outside the main loop. Additionally, the
        necessary includes have to be present for the Data classes
        """
        current_components = set(self.datamodel.components.keys())
        previous_components = set(self.old_components.keys())
        dropped_components = previous_components.difference(current_components)

        for name in dropped_components:
            comps = sorted(self.old_components[name], key=lambda x: x["version"], reverse=True)
            most_recent_comp = comps[0]["definition"]
            most_recent_comp["class"] = DataType(name)
            most_recent_comp["generate_current_version"] = False
            self._generate_component_code(most_recent_comp, comps)

    def _identify_renamed_datatypes(self):
        """Generate code for datatypes that have been renamed, so that their old
        versioned data classes are available in the new dictionary for ROOT"""
        for name, changes in self.changed_datatypes.items():
            for change in changes:
                if isinstance(change["schema_change"], RenamedDataType):
                    old_def = change["definition"].copy()
                    old_def["renamed_to"] = change["schema_change"].name_new
                    old_def["renamed_to_collection"] = (
                        str(DataType(change["schema_change"].name_new)) + "Collection"
                    )
                    old_def["renamed_from_version"] = change["version"]
                    self._process_datatype(name, old_def)
                    break

    def _generate_component_code(self, component, old_comp_versions):
        """Generate the component code for a given component definition and old
        versions of it"""
        includes = set(self._get_member_includes(component["Members"]))
        includes.update(component.get("ExtraCode", {}).get("includes", "").split("\n"))
        component["includes"] = self._sort_includes(includes)

        # Add old versions **even if they are identical**
        component["old_versions"] = old_comp_versions
        # update includes if necessary
        for old_comp in old_comp_versions:
            includes.update(self._get_member_includes(old_comp["definition"]["Members"]))

        self._fill_templates("Component", component)

        return component

    def _read_old_schemas(self):
        """Read the old datamodel schema, determine whether all evolutions are
        possible and store information about components and datatypes that
        changed.
        """
        old_datamodels = {}
        reader = PodioConfigReader()
        # Read the current model again into a "new" namespace to have it more
        # easily discerned from the "old" model
        datamodel_new = reader.read(self.yamlfile, package_name="new")
        comparator = DataModelComparator(datamodel_new)
        judge = SchemaEvolutionJudge(comparator.datamodel_new, evolution_file=self.evolution_file)

        # Process each old schema version
        for old_yamlfile in self.old_yamlfiles:
            datamodel_old = reader.read(old_yamlfile, package_name="old", ignore_extracode=True)
            detected_changes = comparator.compare(datamodel_old)
            comparison_results = judge.judge(datamodel_old, detected_changes)

            # some sanity checks
            if len(comparison_results.errors) > 0:
                print(f"The given datamodels '{self.yamlfile}' and '{old_yamlfile}' \
have unresolvable schema evolution incompatibilities:")
                for error in comparison_results.errors:
                    print(error)
                sys.exit(-1)
            if len(comparison_results.warnings) > 0:
                print(f"The given datamodels '{self.yamlfile}' and '{old_yamlfile}' \
have resolvable schema evolution incompatibilities:")
                for warning in comparison_results.warnings:
                    print(warning)
                sys.exit(-1)

            old_schema_version = comparison_results.old_datamodel.schema_version
            old_datamodels[old_schema_version] = comparison_results.old_datamodel

            # Store old definitions for items that have actually changed
            # TODO: Move this somewher else?  # pylint: disable=fixme
            for change in comparison_results.schema_changes:
                if hasattr(change, "klassname"):
                    # Handle components (both existing and removed)
                    if change.klassname in comparison_results.old_datamodel.components:
                        self.changed_components[change.klassname].append(
                            {
                                "version": old_schema_version,
                                "definition": comparison_results.old_datamodel.components[
                                    change.klassname
                                ],
                                "schema_change": change,
                            }
                        )
                    # Handle datatypes (both existing and removed)
                    elif change.klassname in comparison_results.old_datamodel.datatypes:
                        self.changed_datatypes[change.klassname].append(
                            {
                                "version": old_schema_version,
                                "definition": comparison_results.old_datamodel.datatypes[
                                    change.klassname
                                ],
                                "schema_change": change,
                            }
                        )

        return old_datamodels

    def _get_absent_relations(self, name, datatype):
        """Map old schema versions to the indices of the relations that have been
        added after them, i.e. that are not stored in files of that version"""
        relations = datatype["OneToManyRelations"] + datatype["OneToOneRelations"]
        relation_names = [rel.name for rel in relations]
        absent_relations = defaultdict(list)
        for change in self.changed_datatypes.get(name, []):
            if isinstance(change["schema_change"], AddedMultiRelation):
                absent_relations[change["version"]].append(
                    relation_names.index(change["schema_change"].member.name)
                )
        return dict(absent_relations)

    def _invert_interfaces(self):
        """'Invert' the interfaces to have a mapping of types and their usage in
        interfaces.

        This is necessary to declare the interface types as friends of the
        classes they wrap in order to more easily access some internals.
        """
        types_in_interfaces = defaultdict(list)
        for name, interface in self.datamodel.interfaces.items():
            for if_type in interface["Types"]:
                types_in_interfaces[if_type.full_type].append(name)

        return types_in_interfaces

    def _prepare_iorule_component(self, name, component, schema_change, version):
        """Prepare the iorule for a given component schema change"""
        comp_type = DataType(name)

        if isinstance(schema_change, RenamedMember):
            for member in component["Members"]:
                if schema_change.member_name_old == member.name:
                    member_type = member.full_type
                    break

            return RootIoRule(
                sourceClass=comp_type.full_type,
                targetClass=comp_type.full_type,
                source=f"{member_type} {schema_change.member_name_old}",
                target=schema_change.member_name_new,
                code=f"{schema_change.member_name_new} = onfile.{schema_change.member_name_old};",
                version=version,
            )

        return None

    def _prepare_iorule_datatype(self, name, definition, schema_change, version):
        """Prepare the iorule for a given datatype schema change"""
        datatype = DataType(name)

        if isinstance(schema_change, RenamedMember):
            for member in definition["Members"]:
                if schema_change.member_name_old == member.name:
                    member_type = member.full_type
                    break

            return [
                RootIoRule(
                    sourceClass=f"{datatype.full_type}Data",
                    targetClass=f"{datatype.full_type}Data",
                    source=f"{member_type} {schema_change.member_name_old}",
                    target=schema_change.member_name_new,
                    code=(
                        f"{schema_change.member_name_new} = "
                        f"onfile.{schema_change.member_name_old};"
                    ),
                    version=version,
                )
            ]

        if isinstance(schema_change, RenamedDataType):
            new_type = DataType(schema_change.name_new)
            iorules = []
            for member in definition["Members"]:
                member_type = member.full_type
                iorules.append(
                    RootIoRule(
                        sourceClass=f"{datatype.full_type}Data",
                        targetClass=f"{new_type.full_type}Data",
                        source=f"{member_type} {member.name}",
                        target=member.name,
                        code=f"{member.name} = onfile.{member.name};",
                        version=version,
                    )
                )
            return iorules

        return []

    def _is_renamed_datatype(self, name):
        """Check if a datatype is being renamed (has a RenamedDataType schema change)"""
        for old_dtypes in self.changed_datatypes.get(name, []):
            if isinstance(old_dtypes["schema_change"], RenamedDataType):
                return True
        return False

    def _get_renamed_datatype_names(self):
        """Get the old names of datatypes that are being renamed"""
        names = []
        for name, changes in self.changed_datatypes.items():
            for change in changes:
                if isinstance(change["schema_change"], RenamedDataType):
                    names.append(name)
                    break
        return names

    def _prepare_iorules(self):
        """Create all the necessary I/O rules to do ROOT schema evolution
        outside of its automatic capabilities"""
        iorules = []
        for name, old_comps in self.changed_components.items():
            for comp in old_comps:
                rule = self._prepare_iorule_component(
                    name, comp["definition"], comp["schema_change"], comp["version"]
                )
                if rule is not None:
                    iorules.append(rule)

        for name, old_dtypes in self.changed_datatypes.items():
            for dtype in old_dtypes:
                iorules.extend(
                    self._prepare_iorule_datatype(
                        name,
                        dtype["definition"],
                        dtype["schema_change"],
                        dtype["version"],
                    )
                )

        return [r for r in iorules if r is not None]

    def _write_cmake_lists_file(self):
        """Write the names of all generated header and src files into cmake lists"""
        header_files = list(f for f in self.generated_files if f.endswith(".h"))
        src_files = (f for f in self.generated_files if f.endswith(".cc"))
        xml_files = (f for f in self.generated_files if f.endswith(".xml"))

        # Sort header files so that Collection headers appear first. This is
        # necessary for cling to load things in the correct order for some
        # reason. See https://github.com/AIDASoft/podio/issues/892
        header_files.sort(key=lambda f: (0 if "Collection.h" in f else 1, f))

        def _write_list(name, target_folder, files, comment):
            """Write all files into a cmake variable using the target_folder as path to the
            file"""
            list_cont = []

            list_cont.append(f"# {comment}")
            list_cont.append(f"SET({name}")
            for full_file in files:
                fname = os.path.basename(full_file)
                list_cont.append(f"  {os.path.join(target_folder, fname)}")

            list_cont.append(")")

            return "\n".join(list_cont)

        full_contents = ["#-- AUTOMATICALLY GENERATED FILE - DO NOT EDIT -- \n"]
        full_contents.append(
            _write_list(
                "headers",
                r"${ARG_OUTPUT_FOLDER}/${datamodel}",
                header_files,
                "Generated header files",
            )
        )

        full_contents.append(
            _write_list(
                "sources",
                r"${ARG_OUTPUT_FOLDER}/src",
                src_files,
                "Generated source files",
            )
        )

        full_contents.append(
            _write_list(
                "selection_xml",
                r"${ARG_OUTPUT_FOLDER}/src",
                xml_files,
                "Generated xml files",
            )
        )

        write_file_if_changed(
            f"{self.install_dir}/podio_generated_files.cmake",
            "\n".join(full_contents),
            self.any_changes,
        )

    def _write_all_collections_header(self):
        """Write a header file that includes all collection headers"""
        collection_files = (
            x.split("::")[-1] + "Collection.h"
            for x in list(self.datamodel.datatypes.keys()) + list(self.datamodel.links.keys())
        )
        self._write_file(
            f"{self.package_name}.h",
            self._eval_template(
                "datamodel.h.jinja2",
                {
                    "includes": collection_files,
                    "incfolder": self.incfolder,
                    "package_name": self.package_name,
                    "datatypes": self.datamodel.datatypes,
                    "links": self.datamodel.links,
                    "interfaces": self.datamodel.interfaces,
                },
            ),
        )

    def _write_links_registration_file(self, links):
        """Write a .cc file that registers all the link collections that were
        defined with this datamodel"""
        link_data = {"links": links, "incfolder": self.incfolder}
        self._write_file(
            "DatamodelLinks.cc",
            self._eval_template("DatamodelLinks.cc.jinja2", link_data),
        )
        if "SIO" in self.io_handlers:
            self._write_file(
                "DatamodelLinkSIOBlock.cc",
                self._eval_template("DatamodelLinksSIOBlock.cc.jinja2", link_data),
            )

    def _write_edm_def_file(self):
        """Write the edm definition to a compile time string"""
        model_encoder = DataModelJSONEncoder()
        data = {
            "package_name": self.package_name,
            "edm_definition": model_encoder.encode(self.datamodel),
            "incfolder": self.incfolder,
            "schema_version": self.datamodel.schema_version,
            "datatypes": self.datamodel.datatypes,
            "datamodel_version": self.datamodel_version,
        }

        def quoted_sv(string):
            return f'"{string}"sv'

        self.env.filters["quoted_sv"] = quoted_sv

        self._write_file(
            "DatamodelDefinition.h",
            self._eval_template("DatamodelDefinition.h.jinja2", data),
        )

    def _create_selection_xml(self):
        """Create the selection xml that is necessary for ROOT I/O"""
        # Collect old schema components and datatypes for dictionary generation
        old_schema_components = []
        old_schema_datatypes = []

        for component_name, old_versions in self.old_components.items():
            for old_version in old_versions:
                old_schema_components.append(
                    {
                        "class": DataType(component_name),
                        "version": old_version["version"],
                    }
                )

        for datatype_name, old_versions in self.old_datatypes.items():
            if datatype_name not in self.datamodel.datatypes:
                if not self._is_renamed_datatype(datatype_name):
                    continue
            for old_version in old_versions:
                old_schema_datatypes.append(
                    {
                        "class": DataType(datatype_name),
                        "version": old_version["version"],
                    }
                )

        iorules = self._prepare_iorules()

        datatypes = [DataType(d) for d in self.datamodel.datatypes]
        renamed_types = self._get_renamed_datatype_names()
        datatypes.extend(DataType(name) for name in renamed_types)

        data = {
            "version": self.datamodel.schema_version,
            "components": [DataType(c) for c in self.datamodel.components],
            "datatypes": datatypes,
            "old_schema_versions": list(self.old_datamodels.keys()),
            "old_schema_components": old_schema_components,
            "old_schema_datatypes": old_schema_datatypes,
            "iorules": iorules,
        }

        self._write_file("selection.xml", self._eval_template("selection.xml.jinja2", data))

    def _get_member_includes(self, members):
        """Process all members and gather the necessary includes"""
        includes = set()
        includes.update(*(m.includes for m in members))
        for member in members:
            if member.is_array and not member.is_builtin_array:
                include_from = IncludeFrom.INTERNAL
                if self.upstream_edm and member.array_type in self.upstream_edm.components:
                    include_from = IncludeFrom.EXTERNAL
                includes.add(self._build_include_for_class(member.array_bare_type, include_from))

            includes.add(self._build_include(member))

        return self._sort_includes(includes)

    def _needs_include(self, classname) -> IncludeFrom:
        """Check whether the member needs an include from within the datamodel"""
        if (
            classname in self.datamodel.components
            or classname in self.datamodel.datatypes
            or classname in self.datamodel.interfaces
            or classname in self.old_components
            or classname in self.old_datatypes
        ):
            return IncludeFrom.INTERNAL

        if self.upstream_edm:
            if (
                classname in self.upstream_edm.components
                or classname in self.upstream_edm.datatypes
                or classname in self.upstream_edm.interfaces
            ):
                return IncludeFrom.EXTERNAL

        return IncludeFrom.NOWHERE

    def _build_include(self, member):
        """Return the include statement for the passed member."""
        return self._build_include_for_class(
            member.bare_type, self._needs_include(member.full_type)
        )

    def _build_include_for_class(self, classname, include_from: IncludeFrom) -> str:
        """Return the include statement for the passed classname"""
        if include_from == IncludeFrom.INTERNAL:
            return f'#include "{self.datamodel.options["includeSubfolder"]}{classname}.h"'
        if include_from == IncludeFrom.EXTERNAL:
            return f'#include "{self.upstream_edm.options["includeSubfolder"]}{classname}.h"'

        # The empty string is filtered by _sort_includes (plus it doesn't hurt in
        # the generated code)
        return ""

    def _sort_includes(self, includes):
        """Sort the includes in order to try to have the std includes at the bottom"""
        package_includes = []
        podio_includes = []
        stl_includes = []
        upstream_includes = []
        for include in (inc.strip() for inc in includes if inc.strip()):
            if self.package_name in include:
                package_includes.append(include)
            elif "podio" in include:
                podio_includes.append(include)
            elif "<" in include and ">" in include:
                stl_includes.append(include)
            elif self.upstream_edm and self.upstream_edm.options["includeSubfolder"] in include:
                upstream_includes.append(include)
            else:
                print(f"Warning: unable to include '{include}'")

        package_includes.sort()
        podio_includes.sort()
        stl_includes.sort()
        upstream_includes.sort()
        return package_includes + upstream_includes + podio_includes + stl_includes
