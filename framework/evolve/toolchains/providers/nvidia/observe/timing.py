from .....observation.probes import Intervals


class Ranges:
    def __init__(self, output_dir):
        import nvtx

        self.nvtx = nvtx
        self.calls = 0

    def intercept(self, device, step):
        self.calls += 1
        handle = self.nvtx.start_range(message=f"step-{step}", domain="EVOLVE")
        return lambda: self.nvtx.end_range(handle)

    def stop(self):
        return dict(ranges=self.calls)


class Timers(Intervals):
    def intercept(self, device, step):
        if not str(device).startswith("cuda"):
            return None
        import torch

        from .timer import read_clock

        with torch.cuda.device(device):
            stream = torch.cuda.current_stream()
            data = torch.empty(2, dtype=torch.int64, device=device)
            read_clock[(1,)](data)

        def finish():
            with torch.cuda.device(device), torch.cuda.stream(stream):
                read_clock[(1,)](data[1:])
                a, b = data.cpu().tolist()
            self.publish((stream.device_index + 1, stream.cuda_stream), a, b, step, 2)

        return finish

    def stop(self):
        return dict(
            invocations=self.calls, clock="globaltimer", scope="One device. Includes instrumentation."
        )
