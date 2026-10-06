import zlib
from fastapi import Request, HTTPException, status

MAX_COMPRESSED_BYTES = 5 * 1024 * 1024      # 5 MB
MAX_DECOMPRESSED_BYTES = 20 * 1024 * 1024   # 20 MB
CHUNK_SIZE = 64 * 1024                       # 64 KB


async def read_and_decompress_payload(request: Request) -> bytes:
    """
    Reads request stream with strict bounded memory limits:
    - Rejects compressed payloads exceeding 5 MB with HTTP 413
    - Rejects decompressed streams exceeding 20 MB with HTTP 413 (zip-bomb protection)
    - Supports gzip (and x-gzip) or identity content-encoding
    """
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            cl = int(content_length)
            if cl > MAX_COMPRESSED_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=f"Compressed payload size {cl} exceeds maximum limit of 5 MB"
                )
        except ValueError:
            pass

    content_encoding = request.headers.get("content-encoding", "").lower()
    is_gzip = "gzip" in content_encoding

    raw_bytes = bytearray()
    async for chunk in request.stream():
        raw_bytes.extend(chunk)
        if len(raw_bytes) > MAX_COMPRESSED_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Payload size exceeds maximum limit of 5 MB"
            )

    if not is_gzip:
        # Check if raw bytes exceed decompressed cap
        if len(raw_bytes) > MAX_DECOMPRESSED_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail="Uncompressed payload size exceeds maximum limit of 20 MB"
            )
        return bytes(raw_bytes)

    # Decompress with zip-bomb protection using zlib
    try:
        # 16 + zlib.MAX_WBITS tells zlib to handle gzip header and checksum
        decompressor = zlib.decompressobj(16 + zlib.MAX_WBITS)
        decompressed_chunks = []
        total_decompressed = 0
        
        # Process raw_bytes in chunks
        offset = 0
        raw_len = len(raw_bytes)
        while offset < raw_len:
            end = min(offset + CHUNK_SIZE, raw_len)
            part = raw_bytes[offset:end]
            offset = end
            
            decomp = decompressor.decompress(part)
            if decomp:
                total_decompressed += len(decomp)
                if total_decompressed > MAX_DECOMPRESSED_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail="Decompressed payload size exceeds maximum limit of 20 MB"
                    )
                decompressed_chunks.append(decomp)
        
        # Flush any trailing bytes
        decomp = decompressor.flush()
        if decomp:
            total_decompressed += len(decomp)
            if total_decompressed > MAX_DECOMPRESSED_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="Decompressed payload size exceeds maximum limit of 20 MB"
                )
            decompressed_chunks.append(decomp)
            
        return b"".join(decompressed_chunks)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Malformed gzip compressed payload: {e}"
        )
