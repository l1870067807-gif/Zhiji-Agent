"""Read-only WMI worker. No user input, no remote host and no serial numbers."""
import json
from comtypes import COMError
from comtypes.client import CreateObject


QUERIES = {
    "cpu": ("Win32_Processor", ("Name", "NumberOfCores", "NumberOfLogicalProcessors")),
    "gpu": ("Win32_VideoController", ("Name",)),
    "memory": ("Win32_PhysicalMemory", ("Capacity", "SMBIOSMemoryType")),
    "board": ("Win32_BaseBoard", ("Manufacturer", "Product")),
    "disks": ("Win32_DiskDrive", ("Model", "Size")),
    "os": ("Win32_OperatingSystem", ("Caption", "BuildNumber")),
}


def collect(service):
    profile = {}
    for group, (table, fields) in QUERIES.items():
        query = f"SELECT {','.join(fields)} FROM {table}"
        try:
            profile[group] = [
                {name: row.Properties_.Item(name).Value for name in fields}
                for row in service.ExecQuery(query)
            ]
        except (COMError, OSError, AttributeError):
            # If a provider fails, don't mistake partial records for a complete list.
            profile[group] = []
    return profile


if __name__ == "__main__":
    locator = CreateObject("WbemScripting.SWbemLocator", dynamic=True)
    local = locator.ConnectServer(".", r"root\cimv2")
    print(json.dumps(collect(local)))
