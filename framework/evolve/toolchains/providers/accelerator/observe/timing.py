from .....observation.probes import Intervals


class Events(Intervals):
    def __init__(self, output_dir):
        import torch

        super().__init__(output_dir)
        self.kind = torch.accelerator.current_accelerator().type

    def intercept(self, device, step):
        if str(device).partition(":")[0] != self.kind:
            return None
        import torch

        target = torch.device(device)
        with torch.accelerator.device_index(target.index):
            stream = torch.accelerator.current_stream(target.index)
            key = (stream.device_index + 1, stream.stream_id & ((1 << 64) - 1))
            with self.lock:
                if key not in self.origins:
                    origin = torch.Event(stream.device, enable_timing=True)
                    origin.record(stream)
                    self.origins[key] = origin
                origin = self.origins[key]
            begun = torch.Event(stream.device, enable_timing=True)
            ended = torch.Event(stream.device, enable_timing=True)
            begun.record(stream)

        def finish():
            ended.record(stream)
            ended.synchronize()
            start = round(origin.elapsed_time(begun) * 1_000_000)
            end = max(start, round(origin.elapsed_time(ended) * 1_000_000))
            self.publish(key, start, end, step, 1)

        return finish
