import subprocess, sys, time
p = subprocess.Popen(sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
for l in p.stdout: print("%.3f %s" % (time.time(), l.rstrip()), flush=True)
