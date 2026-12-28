import sys
sys.path.append('/apps')
from scheduler import get_scheduler
from brain_slug import BrainSlug
get_scheduler().main(BrainSlug())
