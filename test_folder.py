import docker
try:
    client = docker.from_env()
    print(f"Docker Version: {client.version()['Version']}")
    print("✅ Python successfully connected to Docker Engine!")
except Exception as e:
    print(f"❌ Connection Failed: {e}")