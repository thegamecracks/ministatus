from ministatus.bot.bot import Bot

from .cog import StatusCog


async def setup(bot: Bot) -> None:
    import matplotlib as mpl  # noqa: PLC0415

    mpl.use("Agg")

    await bot.add_cog(StatusCog(bot))
