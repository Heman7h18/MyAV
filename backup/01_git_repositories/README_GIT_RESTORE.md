# Restoring Git Repositories on Your New PC

These `.bundle` files are complete, standalone Git archives containing all branches, tags, and commits.

### 1. Restore MyAV:
```bash
git clone MyAV_full_repo.bundle MyAV
cd MyAV
# If you want to apply uncommitted work that was in progress on your laptop:
git apply ../01_git_repositories/MyAV_uncommitted_working.patch
```

### 2. Restore dmrforhemanth:
```bash
git clone dmrforhemanth.bundle dmrforhemanth
cd dmrforhemanth
git apply ../01_git_repositories/dmrforhemanth_uncommitted.patch
```

### 3. Restore pfb_channelizer_gen:
```bash
git clone pfb_channelizer_gen.bundle pfb_channelizer_gen
cd pfb_channelizer_gen
git apply ../01_git_repositories/pfb_channelizer_gen_uncommitted.patch
```

### 4. Restore fpga-uhd-3.15 customizations:
In your fresh UHD 3.15 checkout, apply the patch:
```bash
cd fpga-uhd-3.15
git apply ../01_git_repositories/fpga_uhd_3.15_uncommitted_changes.patch
```
