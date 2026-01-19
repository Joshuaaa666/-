# Copyright 2025 Tencent. All rights reserved.
import msgpack


def pack(data, use_bin_type=True):
    """Serialize Python object to msgpack format.

    Args:
        data: Python object to be serialized (dict, list, str, etc.)
        use_bin_type: Whether to use msgpack's binary type for bytes

    Returns:
        bytes: Serialized data in msgpack format

    Note:
        use_bin_type=True ensures bytes are packed using msgpack's binary type
        for better efficiency and compatibility with modern msgpack implementations
    """
    return msgpack.packb(data, use_bin_type=use_bin_type)


def unpack(packed_data, raw=False):
    """Deserialize msgpack data back to Python object.

    Args:
        packed_data: bytes containing msgpack serialized data
        raw: If True, returns raw bytes instead of str for string data

    Returns:
        object: Deserialized Python object (typically dict or list when unpacking structured data)

    Note:
        raw=False ensures strings are decoded to Python str type by default
    """
    return msgpack.unpackb(packed_data, raw=raw)


def compress_data_zlib(data):
    import zlib
    compressed_data = zlib.compress(
        data, level=zlib.Z_BEST_COMPRESSION)
    return compressed_data


def decompress_data_zlib(compressed_data):
    import zlib
    decompressed_data = zlib.decompress(compressed_data)
    return decompressed_data


def load_npz_data_from_bytesio(npz_data):
    """Load NPZ data from bytes.

    Args:
        npz_data: Bytes containing NPZ format data

    Returns:
        The loaded numpy data

    Raises:
        ValueError: If input data is empty or invalid
        EOFError: If data is corrupted or incomplete
    """
    import numpy as np
    from io import BytesIO

    if not npz_data:
        print("Input NPZ data cannot be empty")
        return None

    try:
        buffer = BytesIO(npz_data)
        data = np.load(buffer)
        return data
    except Exception as e:  # pylint: disable=broad-except
        raise EOFError(f"Failed to load NPZ data: {str(e)}") from e


def convert_bytes_to_base64(byte_data: bytes) -> str:
    """Convert bytes data to base64 encoded string.

    Args:
        byte_data: Raw bytes data to be encoded

    Returns:
        str: Base64 encoded string (UTF-8)

    Raises:
        UnicodeError: If UTF-8 decoding fails
    """
    import base64
    if not byte_data:
        print("Input byte_data cannot be empty")
        return None

    try:
        return base64.b64encode(byte_data).decode('utf-8')
    except UnicodeError as e:  # pylint: disable=broad-except
        print(f"Error encoding base64 data: {e}")
        return None


def convert_base64_to_bytes(base64_data: str) -> bytes:
    """Convert base64 encoded string to bytes.

    Args:
        base64_data: Base64 encoded string (UTF-8)

    Returns:
        Decoded bytes data

    Raises:
        binascii.Error: If base64 decoding fails
        UnicodeError: If UTF-8 encoding fails
    """
    import base64
    import binascii
    if not base64_data:
        print("Input base64_data cannot be empty")
        return None

    try:
        return base64.b64decode(base64_data.encode('utf-8'))
    except (binascii.Error, UnicodeError) as e:
        print(f"Error decoding base64 data: {e}")
        return None


def get_total_size(obj, seen=None):
    """
    Recursively calculate the total memory size of an object and its contents.

    Args:
        obj: The object to calculate size for (any Python object)
        seen: Set of object ids already processed (used internally to handle circular references)

    Returns:
        int: Total memory size in bytes

    Note:
        - Uses sys.getsizeof() for base size calculation
        - Handles common container types (list, tuple, set, dict)
        - Automatically avoids double-counting objects due to circular references
        - Does not include memory used by Python interpreter overhead
    """
    import sys
    size = sys.getsizeof(obj)
    if seen is None:
        seen = set()

    obj_id = id(obj)
    if obj_id in seen:
        return 0
    seen.add(obj_id)

    if isinstance(obj, (list, tuple, set, frozenset)):
        size += sum(get_total_size(item, seen) for item in obj)
    elif isinstance(obj, dict):
        size += sum(get_total_size(k, seen) + get_total_size(v, seen) for k, v in obj.items())

    return size


def calc_data_mem_size(data):
    """
    Calculate the memory size of data in kilobytes (KB) using sys.getsizeof.

    Args:
        data: Data to calculate size for, can be:
            - str: will be encoded as UTF-8
            - bytes/bytearray: used directly
            - other types: returns their direct memory size

    Returns:
        float: Size of data in KB
    """
    import sys
    try:
        if isinstance(data, str):
            byte_data = data.encode('utf-8')
            return sys.getsizeof(byte_data) / 1024.0
        elif isinstance(data, (bytes, bytearray)):
            return sys.getsizeof(data) / 1024.0
        else:
            return sys.getsizeof(data) / 1024.0
    except (AttributeError, UnicodeError):
        print(f"Error: cannot calculate size for type {type(data)}")
        return 0.0


def merge_graph_node_and_pcl(graph_node_list: dict, object_id_pointcloud_npz):
    """Merge graph node and point cloud data into a single dictionary"""
    if object_id_pointcloud_npz is None:
        return

    # Decode pointcloud data
    pcl_bytes = convert_base64_to_bytes(object_id_pointcloud_npz)
    object_id_pointcloud = load_npz_data_from_bytesio(pcl_bytes)

    # Create mapping from node id to node index for faster lookup
    node_id_to_index = {str(node.get('id')): idx for idx, node in enumerate(graph_node_list)}

    # Iterate through all pointcloud data
    for obj_id, pointcloud in object_id_pointcloud.items():
        # Find corresponding node in graph
        node_idx = node_id_to_index.get(str(obj_id))
        if node_idx is not None:
            # Add pointcloud data to the node
            # TODO(popshzhang): Graph Visualizer need to parse `numpy.array` directly
            graph_node_list[node_idx]['pointcloud'] = pointcloud.tolist()


def decode_graph(graph_str: str, pcd_str: str, decode_pcl: bool):
    nodes_str = graph_str
    graph_json = None
    if nodes_str != '':
        nodes_str = convert_base64_to_bytes(nodes_str)
        graph_json = unpack(nodes_str)
        if decode_pcl and pcd_str:
            object_id_pointcloud_npz = pcd_str
            merge_graph_node_and_pcl(graph_json, object_id_pointcloud_npz)
    return graph_json
