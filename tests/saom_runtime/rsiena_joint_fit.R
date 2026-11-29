# Actual independent RSiena estimator, ordinary sample-derived calibration.
suppressPackageStartupMessages(library(RSiena))
options(digits=17,warn=1)
args <- commandArgs(trailingOnly=TRUE)
stopifnot(length(args)==4L,as.character(packageVersion("RSiena"))=="1.5.0")
folder <- normalizePath(args[1],mustWork=TRUE)
waves <- as.integer(args[2])
seed <- as.integer(args[3])
replicates <- as.integer(args[4])
stopifnot(waves==4L,!is.na(seed),replicates==4000L)
script_arg <- grep("^--file=",commandArgs(trailingOnly=FALSE),value=TRUE)
stopifnot(length(script_arg)==1L)
source(file.path(dirname(normalizePath(sub("^--file=","",script_arg))),"rsiena_joint_model.R"))
# Requested values are the cusna default initial vector, not generating truth.
alg <- sienaAlgorithmCreate(projname=NULL,cond=FALSE,simOnly=FALSE,
    useStdInits=FALSE,dolby=FALSE,nsub=4,n3=replicates,seed=seed)
ans <- siena07(alg,data=dat,effects=eff,batch=TRUE,verbose=FALSE,
    silent=TRUE,useCluster=FALSE)
stopifnot(isTRUE(ans$OK),identical(ans$termination,"OK"),
    ans$Phase3nits==replicates,!ans$x$simOnly,!ans$x$useStdInits)
after <- keys(ans$requestedEffects,free_required=FALSE)
p <- length(after)
stopifnot(length(after)==length(before),setequal(after,before),
    length(ans$theta)==p,length(ans$targets)==p,
    length(ans$se)==p,length(ans$tconv)==p,length(ans$fixed)==p,
    length(ans$diver)==p,
    identical(dim(ans$sf),c(replicates,p)),identical(dim(ans$covtheta),c(p,p)),
    all(is.finite(ans$theta)),all(is.finite(ans$sf)),all(is.finite(ans$targets)),
    !anyNA(ans$fixed),!anyNA(ans$diver))
ord <- match(requested$key,after)
moments <- sweep(ans$sf,2,as.numeric(ans$targets),"+")[,ord,drop=FALSE]
result <- data.frame(key=requested$key,initial=requested$theta,theta=ans$theta[ord],
    target=as.numeric(ans$targets)[ord],mean=colMeans(moments),
    sd=apply(moments,2,sd),se=ans$se[ord],tconv=ans$tconv[ord],
    fixed=as.integer(ans$fixed[ord] | ans$requestedEffects$fix[ord]),
    diver=as.integer(ans$diver[ord]),check.names=FALSE)
write.table(result,file.path(folder,"fit.tsv"),sep="\t",quote=FALSE,row.names=FALSE,na="NA")
write.table(cov(moments),file.path(folder,"fit-moment-covariance.tsv"),sep="\t",
    quote=FALSE,row.names=FALSE,col.names=FALSE,na="NA")
write.table(ans$covtheta[ord,ord,drop=FALSE],file.path(folder,"fit-parameter-covariance.tsv"),
    sep="\t",quote=FALSE,row.names=FALSE,col.names=FALSE,na="NA")
stopifnot(length(ans$n)==1L,length(ans$tconv.max)==1L,
    length(ans$restarted)==1L,!is.na(ans$restarted))
write.table(data.frame(key=c("RSiena","R","replicates","seed","behavior_range",
    "similarity_mean","tconv_max","iteration_counter","restarted"),
    value=c(as.character(packageVersion("RSiena")),as.character(getRversion()),
        as.character(ans$Phase3nits),as.character(seed),
        as.character(attr(dat$depvars$level,"range")),
        format(attr(dat$depvars$level,"simMean"),digits=17,scientific=TRUE),
        format(ans$tconv.max,digits=17,scientific=TRUE),
        as.character(ans$n),as.character(as.integer(ans$restarted)))),
    file.path(folder,"fit-metadata.tsv"),sep="\t",quote=FALSE,row.names=FALSE,na="NA")
cat("RSiena independent estimation completed:",n,"actors,",waves,"waves; Phase 3",replicates,"\n")
