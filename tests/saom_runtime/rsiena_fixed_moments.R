# Independent reference runtime, RSiena 1.5.0. No participant data.
suppressPackageStartupMessages(library(RSiena))
options(digits = 17, warn = 1)
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args)==4L, as.character(packageVersion("RSiena"))=="1.5.0")
folder <- normalizePath(args[1], mustWork=TRUE)
waves <- as.integer(args[2])
seed <- as.integer(args[3])
replicates <- as.integer(args[4])
stopifnot(waves %in% c(2L,4L), !is.na(seed), replicates==4096L)
script_arg <- grep("^--file=",commandArgs(trailingOnly=FALSE),value=TRUE)
stopifnot(length(script_arg)==1L)
source(file.path(dirname(normalizePath(sub("^--file=","",script_arg))),"rsiena_joint_model.R"))
alg <- sienaAlgorithmCreate(projname=NULL,cond=FALSE,simOnly=TRUE,
    useStdInits=FALSE,dolby=FALSE,nsub=0,n3=replicates,seed=seed)
ans <- siena07(alg,data=dat,effects=eff,batch=TRUE,verbose=FALSE,
    silent=TRUE,useCluster=FALSE)
stopifnot(isTRUE(ans$OK),identical(ans$termination,"OK"),ans$Phase3nits==replicates)
after <- keys(ans$requestedEffects)
p <- length(after)
stopifnot(length(after)==length(before),setequal(after,before),
    length(ans$theta)==p,length(ans$targets)==p,
    all(abs(ans$theta-requested$theta[match(after,requested$key)])<1e-12),
    identical(dim(ans$sf),c(replicates,p)),all(is.finite(ans$sf)),
    all(is.finite(ans$targets)))
# sf is Phase-3 deviations, not the original statistics.
moments <- sweep(ans$sf,2,as.numeric(ans$targets),"+")
ord <- match(requested$key,after)
moments <- moments[,ord,drop=FALSE]
result <- data.frame(key=requested$key,theta=ans$theta[ord],
    target=as.numeric(ans$targets)[ord],mean=colMeans(moments),
    sd=apply(moments,2,sd),check.names=FALSE)
write.table(result,file.path(folder,"reference.tsv"),sep="\t",quote=FALSE,row.names=FALSE)
write.table(cov(moments),file.path(folder,"covariance.tsv"),sep="\t",
    quote=FALSE,row.names=FALSE,col.names=FALSE)
write.table(data.frame(key=c("RSiena","R","replicates","seed","behavior_range","similarity_mean"),
    value=c(as.character(packageVersion("RSiena")),as.character(getRversion()),
        as.character(ans$Phase3nits),as.character(seed),
        as.character(attr(dat$depvars$level,"range")),
        format(attr(dat$depvars$level,"simMean"),digits=17,scientific=TRUE))),
    file.path(folder,"metadata.tsv"),sep="\t",quote=FALSE,row.names=FALSE)
cat("RSiena fixed-parameter reference completed:",n,"actors,",waves,"waves,",replicates,"replicates\n")
