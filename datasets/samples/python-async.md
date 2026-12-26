# Python asyncio pitfalls

A blocking call inside a coroutine stops the whole event loop. Move CPU-heavy work to a process pool and blocking input or output to a thread. asyncio.gather cancels nothing by default when one task fails; TaskGroup does. Keep a reference to every background task, because the loop only holds weak references and the garbage collector may remove a running task.
