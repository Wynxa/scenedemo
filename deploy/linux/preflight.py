"""Execute the CUDA operators used by the application before model loading."""
import argparse
import json
import platform
import sys

def main():
    p=argparse.ArgumentParser();p.add_argument('--allow-cpu',action='store_true');args=p.parse_args()
    import torch
    import torchvision
    from torchvision.ops import nms, roi_align
    info={'python':sys.version.split()[0],'platform':platform.platform(),
          'torch':torch.__version__,'torchvision':torchvision.__version__,'cuda_runtime':torch.version.cuda}
    if not torch.cuda.is_available():
        if not args.allow_cpu:raise RuntimeError('CUDA unavailable. Check nvidia-smi and install the cu128 wheel using install.sh.')
        device='cpu';info['gpu_validated']=False
    else:
        device='cuda';prop=torch.cuda.get_device_properties(0)
        info.update(gpu=prop.name,vram_gib=round(prop.total_memory/1024**3,2),
                    capability=list(torch.cuda.get_device_capability(0)),arch_list=torch.cuda.get_arch_list(),gpu_validated=True)
    with torch.inference_mode():
        a=torch.randn(64,64,device=device);(a@a).sum().item()
        boxes=torch.tensor([[0.,0.,4.,4.],[1.,1.,3.,3.]],device=device)
        kept=nms(boxes,torch.tensor([.9,.8],device=device),.5)
        feat=torch.randn(1,4,8,8,device=device)
        regions=torch.tensor([[0.,0.,0.,4.,4.]],device=device)
        pooled=roi_align(feat,regions,(2,2));assert pooled.shape==(1,4,2,2)
        if device=='cuda':torch.cuda.synchronize()
    info.update(operators=['matmul','torchvision.nms','torchvision.roi_align'],ok=True)
    print(json.dumps(info,indent=2))

if __name__=='__main__':main()
