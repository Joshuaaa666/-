from embodied_perception.common.utils.colored_logger import ColoredLogger
import open3d as o3d
import numpy as np


def get_bounding_box(cfg, pcd):
    logger = ColoredLogger.get_logger(__name__)
    if ("accurate" in cfg.spatial_sim_type or "overlap" in cfg.spatial_sim_type) and len(pcd.points) >= 4:
        try:
            return pcd.get_oriented_bounding_box(robust=True)
        except RuntimeError as e:
            logger.error(f"Met {e}, use axis aligned bounding box instead")
            return pcd.get_axis_aligned_bounding_box()
    elif "orient" in cfg.spatial_sim_type and len(pcd.points) >= 4:
        # from scipy.spatial import ConvexHull
        # # Compute the convex hull
        # pts = np.asarray(pcd.points)
        # hull = ConvexHull(pts)
        # hull_points = pts[hull.vertices]
        # pcd_hull = o3d.geometry.PointCloud()
        # pcd_hull.points = o3d.utility.Vector3dVector(hull_points)
        # return pcd_hull.get_oriented_bounding_box()
        z_axis_aligned_obb = get_bbox_with_z_axis_aligned(pcd)
        if z_axis_aligned_obb is None:
            return None
        return z_axis_aligned_obb
    else:
        return pcd.get_axis_aligned_bounding_box()


def get_bbox_with_z_axis_aligned(pcd):
    from scipy.spatial import ConvexHull
    from shapely.geometry import Polygon

    # Convert input to Open3D point cloud if it's not already
    # Note(popshzhang): The code will get stuck if the input data is not of `o3d.geometry.PointCloud`
    if not isinstance(pcd, o3d.geometry.PointCloud):
        if isinstance(pcd, (list, np.ndarray)):
            pcd_array = np.asarray(pcd)
            if pcd_array.ndim == 2 and pcd_array.shape[1] == 3:
                o3d_pcd = o3d.geometry.PointCloud()
                o3d_pcd.points = o3d.utility.Vector3dVector(pcd_array)
                pcd = o3d_pcd
            else:
                raise ValueError("Input array must be Nx3 shape for point coordinates")
        else:
            raise TypeError("Input must be Open3D PointCloud, list or numpy array")

    # Convert point cloud to numpy array
    pts = np.asarray(pcd.points)

    # Project points onto XY plane for 2D convex hull
    pts_xy = pts[:, :2]
    hull_2d = ConvexHull(pts_xy)
    hull_points_2d = pts_xy[hull_2d.vertices]

    # Find the minimum area rectangle in 2D (rotating calipers)
    poly = Polygon(hull_points_2d)
    if not poly.is_valid:
        return None

    min_rect = poly.minimum_rotated_rectangle
    rect_coords = np.array(min_rect.exterior.coords)[:-1]  # 4 corners

    # Find the rotation angle of the rectangle
    edge_vec = rect_coords[1] - rect_coords[0]
    angle = np.arctan2(edge_vec[1], edge_vec[0])

    # Build rotation matrix to align rectangle with axes
    rot = np.array([
        [np.cos(angle), -np.sin(angle), 0],
        [np.sin(angle), np.cos(angle), 0],
        [0, 0, 1]
    ])

    # Rotate all points to rectangle-aligned frame
    pts_rot = (rot.T @ pts.T).T

    # Get min/max in rotated frame
    min_xyz = pts_rot.min(axis=0)
    max_xyz = pts_rot.max(axis=0)
    extent = max_xyz - min_xyz
    center_rot = (max_xyz + min_xyz) / 2

    # Transform center back to original frame
    center = (rot @ center_rot.reshape(3, 1)).flatten()

    # Create OBB with z-axis aligned to global z
    obb = o3d.geometry.OrientedBoundingBox(center, rot, extent)

    return obb


def get_bbox_with_z_axis_aligned2(pcd):
    from scipy.spatial import ConvexHull
    # 1. Convert point cloud to numpy array
    pts = np.asarray(pcd.points)

    # 2. Compute convex hull vertices
    hull = ConvexHull(pts)
    hull_points = pts[hull.vertices]

    # 3. Perform 2D PCA on the xy-plane to find principal direction
    xy = hull_points[:, :2]
    mean_xy = np.mean(xy, axis=0)
    centered_xy = xy - mean_xy
    cov = np.cov(centered_xy.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    principal_dir = eigvecs[:, np.argmax(eigvals)]

    # 4. Construct rotation matrix with fixed z-axis [0, 0, 1]
    z_axis = np.array([0, 0, 1])
    x_axis = np.array([principal_dir[0], principal_dir[1], 0])
    x_axis /= np.linalg.norm(x_axis)
    y_axis = np.cross(z_axis, x_axis)
    rot = np.vstack([x_axis, y_axis, z_axis]).T  # 3x3 rotation matrix

    # 5. Transform hull points to the local coordinate system
    pts_local = (rot.T @ (hull_points - np.array([mean_xy[0], mean_xy[1], 0])).T).T

    # 6. Compute bounding box extents and center in local coordinates
    min_bound = pts_local.min(axis=0)
    max_bound = pts_local.max(axis=0)
    center_local = (min_bound + max_bound) / 2
    extent = max_bound - min_bound

    # 7. Compute the global center
    center_global = rot @ center_local + np.array([mean_xy[0], mean_xy[1], 0])

    # 8. Create oriented bounding box with fixed z-axis
    obb = o3d.geometry.OrientedBoundingBox()
    obb.center = center_global
    obb.extent = extent
    obb.R = rot

    return obb
