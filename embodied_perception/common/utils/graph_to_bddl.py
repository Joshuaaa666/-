from typing import Dict, Any
from collections import defaultdict
from embodied_perception.common.utils.json_loader import JsonLoader


class GraphToBDDL:
    def __init__(self):
        self.class_counts = {}
        self.relations = []
        self.objects_by_type = defaultdict(list)
        self.id_mapping = {}

    def _get_bddl_id(self, original_id: str) -> str:
        """
        Generate BDDL ID for each objects
        eg: bottle -> bottle.n.01_1
        """

        actual_type = original_id.split('_')[0]

        if actual_type not in self.class_counts:
            self.class_counts[actual_type] = 0

        count = self.class_counts[actual_type]
        self.class_counts[actual_type] += 1
        return f"{actual_type}.n.01_{count}"

    def _get_id_mapping(self, node: Dict[str, Any]) -> None:
        if node['type'].lower() != 'object':
            return
        self.id_mapping[node['id']] = self._get_bddl_id(node['id'])

    def _process_node(self, node: Dict[str, Any]) -> None:
        if node['type'].lower() != 'object':
            return

        actual_type = node['id'].split('_')[0]
        bddl_id = self.id_mapping[node['id']]
        type_name = f"{actual_type}.n.01"

        self.objects_by_type[type_name].append(bddl_id)

        # Handle spatial relationship
        if 'relations' in node and node['relations']:
            for target, relation in node['relations'].items():
                target_bddl = self.id_mapping[target]
                self.relations.append(f"({relation} {bddl_id} {target_bddl})")

        # Handle parent and child relationships
        if 'parent' in node and node['parent']:
            for par in node['parent']:
                parent_parts = par.split('_')
                parent_type = parent_parts[0]
                parent_num = parent_parts[-1]

                if parent_type == 'view':
                    self.relations.append(f"(within {bddl_id} view_{parent_num})")

                elif parent_type == 'room':
                    self.relations.append(f"(inroom {bddl_id} room_{parent_num})")

                elif parent_type == 'floor':
                    self.relations.append(f"(onfloor {bddl_id} floor_{parent_num})")

    def convert(self, graph_data: str) -> str:

        self.class_counts.clear()
        self.relations.clear()
        self.objects_by_type.clear()

        for node in graph_data:
            self._get_id_mapping(node)

        for node in graph_data:
            self._process_node(node)

        bddl = "(:objects\n"

        for type_name, objects in sorted(self.objects_by_type.items()):
            objects_str = " ".join(sorted(objects))
            bddl += f"{objects_str} - {type_name}\n"
        bddl += ")\n\n"

        bddl += "(:init\n"

        for rel in sorted(self.relations):
            bddl += f"{rel}\n"
        bddl += ")"

        return bddl


def main():
    import argparse
    parser = argparse.ArgumentParser(description='')
    parser.add_argument(
        '--graph_json', type=str,
        default='',
        help='Path to graph json file')
    args = parser.parse_args()

    json_data = JsonLoader().load(args.graph_json)
    converter = GraphToBDDL()
    print(converter.convert(json_data))


if __name__ == "__main__":
    main()
