# Start the TiDAL launcher as boot.py does, then launch Brain Slug the way a button press does.
from app_launcher import Launcher
from scheduler import get_scheduler
m = Launcher()
Launcher._singleton = m
get_scheduler().after(3000, lambda: m.launch('brain_slug', 'BrainSlug'))
m.main()
