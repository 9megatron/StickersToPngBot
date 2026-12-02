FROM python:3.11-slim

# Install system dependencies
RUN apt-get update && apt-get install -y \
    ffmpeg \
    git \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN useradd -m -u 1000 botuser

# Set working directory
WORKDIR /app

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create directories
RUN mkdir -p /app/data /app/downloads /app/logs && \
    chown -R botuser:botuser /app

# Switch to non-root user
USER botuser

# Expose port (not needed for polling, but good for health checks)
EXPOSE 8080

# Run the bot
CMD ["python", "main.py"]