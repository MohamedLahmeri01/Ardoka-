import numpy as np
import OpenEXR
from app.reconstruction import Calibration,project,load_depth

def test_metric_depth_projection(tmp_path):
    depth=np.full((3,3),2,dtype=np.float32);depth[0,0]=np.inf
    path=tmp_path/"depth.exr"
    with OpenEXR.File({"type":OpenEXR.scanlineimage},{"Z":depth}) as f:f.write(str(path))
    actual=load_depth(path)
    assert np.isinf(actual[0,0])
    p=project(actual,Calibration(horizontal_fov=90,camera_height=1.5,camera_z=1))
    assert p["point_count"]==8
    xyz=np.array(p["positions"]).reshape(-1,3)
    assert np.allclose(xyz[:,2],-1)
    assert any(np.allclose(v,[0,1.5,-1]) for v in xyz)
    assert len(p["colors"])==24
