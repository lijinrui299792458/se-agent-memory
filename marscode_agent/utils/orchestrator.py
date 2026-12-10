from multiprocessing import Pipe, Queue, Lock
from multiprocessing.connection import Connection
import heapq
import time
import datetime

def sleep_to_tomorrow():
    now = datetime.datetime.today()
    target = now.replace(hour=8, minute=15, second=0, microsecond=0)
    if target < now:
        target += datetime.timedelta(days=1)
    delta_s = (target - now).total_seconds()
    assert delta_s > 0
    time.sleep(delta_s)

class Orchestrator:
    def __init__(self):
        self.verify_lock = Lock()
        self.idxtop = 0
        self.child_pipes: dict[int, Connection] = {}
        self.ingress = Queue()

    def spawn_client(self) -> 'Client':
        idx = self.idxtop
        self.idxtop += 1

        p_recv, p_send = Pipe(duplex=False)
        self.child_pipes[idx] = p_send

        return Client(idx, p_recv, self.ingress, self.verify_lock)

    def mainloop(self):
        pq: list[tuple[str, int]] = []
        openai_fucked = False

        def recv():
            nonlocal openai_fucked

            instance_id, child_idx, msg = self.ingress.get()
            heapq.heappush(pq, (instance_id, child_idx))

            if msg=='openai_fucked':
                openai_fucked = True

        while True:
            if not pq: # if q is empty, wait for a new request and enqueue it
                recv()
            time.sleep(2) # limit recover rate to 30qpm
            while not self.ingress.empty(): # enqueue all remaining requests during waiting
                recv()

            if openai_fucked:
                print('!!! OPENAI FUCKED, SLEEPING')
                sleep_to_tomorrow()
                while not self.ingress.empty(): # ensure no remaining complaints at night
                    recv()
                openai_fucked = False

            # continue one enqueued request
            instance_id, child_idx = heapq.heappop(pq)
            self.child_pipes[child_idx].send('go!')
            #print('Orchestrator: qlen', len(pq)+1, 'allow', child_idx, instance_id)

class Client:
    def __init__(self, idx: int, p_recv: Connection, q: Queue, vlock: Lock):
        self.idx = idx
        self.p_recv = p_recv
        self.q = q
        self.vlock = vlock
        self.instance_id = None

    def enqueue(self, msg=''):
        assert self.instance_id is not None
        print('Client: enqueue', self.idx, self.instance_id)
        self.q.put((self.instance_id, self.idx, msg))

        cmd = self.p_recv.recv()
        assert cmd=='go!'
        print('Client: continue', self.idx, self.instance_id)
