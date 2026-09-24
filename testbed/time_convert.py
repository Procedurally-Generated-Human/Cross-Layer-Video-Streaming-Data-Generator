import time

def steady_to_unix_microseconds(steady_timestamp_us, offset_us):
    """
    Convert steady clock timestamp (microseconds) to Unix epoch timestamp (microseconds)
    
    Args:
        steady_timestamp_us: Timestamp from steady clock in microseconds (from your qlog)
        offset_us: Offset between system time and steady time in microseconds
                  Calculate this once: offset = unix_time_us - steady_time_us
    
    Returns:
        Unix timestamp in microseconds
    """
    return steady_timestamp_us + offset_us

def calculate_offset():
    """
    Calculate the current offset between steady clock and Unix time.
    Run this on the same system that generated your qlog file.
    
    Returns:
        Offset in microseconds to use with steady_to_unix_microseconds()
    """
    import time
    import ctypes
    import sys
    
    if sys.platform == "linux":
        # Use clock_gettime for better precision on Linux
        CLOCK_MONOTONIC = 1
        CLOCK_REALTIME = 0
        
        class timespec(ctypes.Structure):
            _fields_ = [("tv_sec", ctypes.c_long), ("tv_nsec", ctypes.c_long)]
        
        librt = ctypes.CDLL("librt.so.1", use_errno=True)
        clock_gettime = librt.clock_gettime
        clock_gettime.argtypes = [ctypes.c_int, ctypes.POINTER(timespec)]
        
        steady_ts = timespec()
        system_ts = timespec()
        
        # Get both times as close together as possible
        clock_gettime(CLOCK_MONOTONIC, ctypes.byref(steady_ts))
        clock_gettime(CLOCK_REALTIME, ctypes.byref(system_ts))
        
        steady_us = steady_ts.tv_sec * 1_000_000 + steady_ts.tv_nsec // 1000
        system_us = system_ts.tv_sec * 1_000_000 + system_ts.tv_nsec // 1000
        
    else:
        # Fallback for other platforms (less precise)
        steady_us = int(time.perf_counter() * 1_000_000)
        system_us = int(time.time() * 1_000_000)
    
    offset = system_us - steady_us
    return offset

# Example usage:
if __name__ == "__main__":
    # Step 1: Calculate offset (do this once on the system that generated the qlog)
    offset = calculate_offset()
    print(f"Calculated offset: {offset} microseconds")
    
    # Step 2: Convert your qlog timestamps
    qlog_timestamp = 2268451295889  # Your example timestamp
    unix_timestamp = steady_to_unix_microseconds(qlog_timestamp, offset)
    
    print(f"Qlog timestamp: {qlog_timestamp} µs")
    print(f"Unix timestamp: {unix_timestamp} µs")
    print(f"Human readable: {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(unix_timestamp / 1_000_000))} UTC")
    
    # For convenience, here's a simple one-liner function once you know your offset:
    def convert_qlog_time(steady_us, offset=offset):
        return steady_us + offset
    
    # Test it
    converted = convert_qlog_time(qlog_timestamp)
    print(f"One-liner result: {converted} µs")